"""Local-only statistical analysis. Request fields are data, never executable code."""
import io, json, math, base64, warnings, csv, textwrap
import numpy as np
import pandas as pd
from scipy import stats, optimize
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager, ticker
from PIL import Image
import seaborn as sns

DATASETS = {}
ACTIVE_ID = None
NEXT_DS_ID = 1
LAST_RESULT = None

MISSING = ['', 'NA', 'N/A', '#N/A', '#NA', 'NaN', 'NULL', 'null', 'na', 'nan', '#VALUE!', '#DIV/0!', '#REF!', '#NAME?', '#NUM!', '.', '?', 'missing']
MISSING_LOWER = {m.lower() for m in MISSING}

def active_ds():
    if ACTIVE_ID is None or ACTIVE_ID not in DATASETS:
        return None
    return DATASETS[ACTIVE_ID]

def active_df():
    ds = active_ds()
    return ds['df'] if ds else None

def dataset_list():
    return [
        {'id': k, 'name': v['name'], 'rows': len(v['df']), 'cols': len(v['df'].columns), 'columns': list(v['df'].columns), 'active': k == ACTIVE_ID}
        for k, v in DATASETS.items()
    ]

ALT_NAME = {'two-sided': '（雙尾）', 'greater': '（單尾，大於）', 'less': '（單尾，小於）'}

def level_order(col, values):
    """Category order: derived low-to-high levels first, then numeric or natural order."""
    seen = [str(v) for v in dict.fromkeys(pd.Series(values).dropna().astype(str))]
    ds = active_ds()
    known = (ds or {}).get('levels', {}).get(col)
    if known: return [v for v in known if v in seen] + [v for v in seen if v not in known]
    try: return sorted(seen, key=float)
    except ValueError: return sorted(seen)

def split_groups(a, col):
    """(name, sub-frame) pairs in level order for derived columns, otherwise in data order."""
    s = a[col].astype(str)
    ds = active_ds()
    order = level_order(col, s) if col in (ds or {}).get('levels', {}) else list(dict.fromkeys(s))
    return [(g, a[s == g]) for g in order]

def finite(v):
    if isinstance(v, (np.integer,)): return int(v)
    if isinstance(v, (float, np.floating)):
        return float(v) if math.isfinite(v) else None
    if isinstance(v, (np.bool_,)): return bool(v)
    if isinstance(v, (str, int, bool)) or v is None: return v
    if pd.isna(v): return None
    return str(v)

def rows_of(a): return [[finite(v) for v in row] for row in a]

def normalize(d):
    d = d.copy()
    if d.shape[0] == 0 or d.shape[1] == 0: raise ValueError('資料表沒有可分析的觀察值。')
    if d.shape[0] > 100000 or d.shape[1] > 200: raise ValueError('資料量上限為 100,000 列、200 欄。')
    d.columns = [str(c).strip() or f'Column_{i+1}' for i, c in enumerate(d.columns)]
    if not d.columns.is_unique:
        seen = {}
        new_cols = []
        for c in d.columns:
            if c in seen:
                seen[c] += 1
                new_cols.append(f'{c}_{seen[c]}')
            else:
                seen[c] = 1
                new_cols.append(c)
        d.columns = new_cols
    for col in d.columns:
        s = d[col]
        if pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s):
            def _clean(x):
                if isinstance(x, str):
                    t = x.strip()
                    return np.nan if t.lower() in MISSING_LOWER else t
                return x
            s = s.map(_clean)
            n = pd.to_numeric(s, errors='coerce')
            if s.notna().any() and n.notna().sum() == s.notna().sum():
                s = n
            d[col] = s
        if pd.api.types.is_numeric_dtype(d[col]):
            d[col] = d[col].replace([np.inf, -np.inf], np.nan)
    return d

def describe_dataset(page=1, page_size=20):
    ds = active_ds()
    if ds is None:
        return {'datasets': dataset_list(), 'empty': True}
    df = ds['df']
    columns = []
    for c in df.columns:
        s = df[c]
        valid = int(s.notna().sum())
        numerical = valid > 0 and pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)
        count = int(s.nunique(dropna=True))
        cats = []
        counts = {}
        if 0 < count <= 100:
            non_null = s.dropna().astype(str)
            vc = non_null.value_counts(sort=False)
            cats = level_order(c, non_null) if c in ds.get('levels', {}) else list(dict.fromkeys(non_null.tolist()))
            counts = {k: int(vc[k]) for k in cats}
        columns.append({
            'name': c,
            'numeric': bool(numerical),
            'valid': valid,
            'missing': int(s.isna().sum()),
            'unique': count,
            'categories': cats,
            'counts': counts,
            'derived': c in ds.get('levels', {}),
        })
    total = len(df)
    ps = max(1, min(500, int(page_size)))
    pages = max(1, math.ceil(total / ps))
    pg = max(1, min(pages, int(page)))
    start = (pg - 1) * ps
    end = min(total, start + ps)
    return {
        'id': ACTIVE_ID,
        'name': ds['name'],
        'sheet': ds['sheet'],
        'sheets': ds['sheets'],
        'rows': total,
        'columns': columns,
        'missing': int(df.isna().sum().sum()),
        'preview': rows_of(df.iloc[start:end].itertuples(index=False, name=None)),
        'page': pg,
        'pageSize': ps,
        'totalPages': pages,
        'rowStart': start + 1 if total else 0,
        'rowEnd': end,
        'datasets': dataset_list(),
    }

def preview_page(page=1, page_size=20):
    df = active_df()
    if df is None: raise ValueError('請先匯入資料。')
    total = len(df)
    ps = max(1, min(500, int(page_size)))
    pages = max(1, math.ceil(total / ps))
    pg = max(1, min(pages, int(page)))
    start = (pg - 1) * ps
    end = min(total, start + ps)
    return {
        'preview': rows_of(df.iloc[start:end].itertuples(index=False, name=None)),
        'page': pg,
        'pageSize': ps,
        'totalPages': pages,
        'rowStart': start + 1 if total else 0,
        'rowEnd': end,
        'rows': total,
    }

def parse_raw(name, raw, sheet=None):
    ext = name.lower().rsplit('.', 1)[-1]
    sheets = []
    selected = None
    if ext in ['csv', 'tsv', 'txt']:
        for enc in ['utf-8-sig', 'utf-8', 'big5', 'cp950']:
            try:
                s = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValueError('無法辨識文字編碼，請改存 UTF-8 CSV。')
        sep = '\t' if ext == 'tsv' else ','
        if ext != 'tsv':
            try:
                sep = csv.Sniffer().sniff(s[:4096], delimiters=',;\t').delimiter
            except csv.Error:
                pass
        d = pd.read_csv(io.StringIO(s), sep=sep, engine='python', keep_default_na=False, na_values=MISSING)
    elif ext == 'json':
        try: obj = json.loads(raw.decode('utf-8-sig'))
        except ValueError: raise ValueError('JSON 格式無法解析，請確認為 UTF-8 編碼。')
        if isinstance(obj, dict) and isinstance(obj.get('data'), list): obj = obj['data']
        try: d = pd.DataFrame(obj)
        except ValueError: raise ValueError('JSON 需為物件陣列，例如 [{"age": 60}, …]。')
        if d.map(lambda v: isinstance(v, (list, dict))).to_numpy().any(): raise ValueError('JSON 含巢狀資料，請先展開為表格。')
    elif ext in ['xlsx', 'xls']:
        with pd.ExcelFile(io.BytesIO(raw), engine='openpyxl' if ext == 'xlsx' else 'xlrd') as xf:
            sheets = xf.sheet_names
            selected = sheet or sheets[0]
            if selected not in sheets: raise ValueError('找不到工作表。')
            d = pd.read_excel(xf, sheet_name=selected, keep_default_na=False, na_values=MISSING)
    else:
        raise ValueError('不支援此檔案格式。')
    return normalize(d), sheets, selected

def load_file(name, raw, sheet=None):
    global ACTIVE_ID, NEXT_DS_ID
    clean, sheets, selected = parse_raw(name, raw, sheet)
    ds_id = f'ds_{NEXT_DS_ID}'
    NEXT_DS_ID += 1
    DATASETS[ds_id] = {'name': name, 'raw': raw, 'sheets': sheets, 'sheet': selected, 'df': clean}
    ACTIVE_ID = ds_id
    return describe_dataset()

def switch_sheet(sheet):
    ds = active_ds()
    if ds is None or ds['raw'] is None: raise ValueError('目前資料表不支援切換工作表。')
    clean, sheets, selected = parse_raw(ds['name'], ds['raw'], sheet)
    ds['df'] = clean
    ds['sheets'] = sheets
    ds['sheet'] = selected
    ds['levels'] = {}
    return describe_dataset()

def select_dataset(ds_id):
    global ACTIVE_ID
    if ds_id not in DATASETS: raise ValueError('找不到指定的資料表。')
    ACTIVE_ID = ds_id
    return describe_dataset()

def remove_dataset(ds_id):
    global ACTIVE_ID
    DATASETS.pop(ds_id, None)
    if ACTIVE_ID == ds_id:
        ACTIVE_ID = next(iter(DATASETS), None)
    return describe_dataset()

def merge_datasets(r):
    global ACTIVE_ID, NEXT_DS_ID
    lid, rid = r.get('leftId'), r.get('rightId')
    if lid not in DATASETS or rid not in DATASETS or lid == rid:
        raise ValueError('請選擇兩份不同的已匯入資料表進行合併。')
    left_ds, right_ds = DATASETS[lid], DATASETS[rid]
    mode = r.get('mode', 'join')
    if mode == 'concat':
        merged = pd.concat([left_ds['df'], right_ds['df']], ignore_index=True)
        mname = f"合併_{left_ds['name'].rsplit('.',1)[0]}+{right_ds['name'].rsplit('.',1)[0]}"
    else:
        lk, rk = r.get('leftKey'), r.get('rightKey')
        how = r.get('how', 'inner')
        if how not in ('inner', 'left', 'outer'): how = 'inner'
        if lk not in left_ds['df'].columns or rk not in right_ds['df'].columns:
            raise ValueError('請選擇有效的合併鍵欄位（例如 Sample ID）。')
        ldf = left_ds['df'].copy()
        rdf = right_ds['df'].copy()
        ldf[lk] = ldf[lk].astype(str).str.strip()
        rdf[rk] = rdf[rk].astype(str).str.strip()
        if lk == rk:
            merged = pd.merge(ldf, rdf, on=lk, how=how, suffixes=('', '_right'))
        else:
            merged = pd.merge(ldf, rdf, left_on=lk, right_on=rk, how=how, suffixes=('', '_right'))
        mname = f"合併_{left_ds['name'].rsplit('.',1)[0]}_{how}"
    clean = normalize(merged)
    ds_id = f'ds_{NEXT_DS_ID}'
    NEXT_DS_ID += 1
    levels = {k: v for d in (right_ds, left_ds) for k, v in d.get('levels', {}).items() if k in clean.columns}
    DATASETS[ds_id] = {'name': mname, 'raw': None, 'sheets': [], 'sheet': None, 'df': clean, 'levels': levels}
    ACTIVE_ID = ds_id
    return describe_dataset()

def data_for(cols, missing='drop'):
    df = active_df()
    if df is None: raise ValueError('請先匯入資料。')
    if not all(c in df.columns for c in cols): raise ValueError('請選擇有效欄位。')
    if len(set(cols)) != len(cols): raise ValueError('請選擇不同欄位。')
    a = df[cols].copy()
    removed = int(a.isna().any(axis=1).sum())
    if removed and missing == 'error': raise ValueError(f'選定欄位含 {removed} 列缺失資料，請更改處理方式。')
    a = a.dropna()
    if a.empty: raise ValueError('排除缺失值後沒有可分析資料。')
    return a, removed

def numeric(s):
    if not pd.api.types.is_numeric_dtype(s) or pd.api.types.is_bool_dtype(s):
        raise ValueError(f'「{s.name}」必須是數值欄位。')
    return s.to_numpy(dtype=float)

def desc(s):
    a = numeric(s)
    return [len(a), np.mean(a), np.std(a, ddof=1) if len(a) > 1 else None, np.median(a), np.quantile(a, .25), np.quantile(a, .75), np.min(a), np.max(a)]

DESC_HEADERS = ['n', '平均值', 'SD', '中位數', 'Q1', 'Q3', '最小值', '最大值']

def fmt_p(p):
    if p is None or not math.isfinite(float(p)): return ''
    return 'p < .001' if p < 0.001 else f'p = {p:.3f}'

def result(title, n, removed, metrics, tables=None, notes=None, p=None, alpha=.05, excluded=0, summary=''):
    global LAST_RESULT
    if p is not None and not math.isfinite(float(p)):
        raise ValueError('統計量或 p 值無法定義，請檢查樣本變異或資料分布。')
    res = {
        'title': title,
        'n': int(n),
        'removed': removed,
        'excluded': excluded,
        'metrics': [[k, finite(v)] for k, v in metrics],
        'tables': tables or [],
        'notes': notes or [],
        'p': finite(p),
        'alpha': alpha,
        'summary': summary,
    }
    LAST_RESULT = res
    return res

def table(title, headers, rows): return {'title': title, 'headers': headers, 'rows': rows_of(rows)}

def holm_adjust(pvals):
    m = len(pvals)
    idx = np.argsort(pvals)
    adj = np.empty(m, dtype=float)
    prev = 0.0
    for rank, i in enumerate(idx):
        val = min(1.0, max(prev, pvals[i] * (m - rank)))
        adj[i] = val
        prev = val
    return adj

def km_curve(times, events):
    order = np.argsort(times)
    t = times[order]
    e = events[order]
    uniq = np.unique(t)
    surv = 1.0
    n_risk = len(t)
    xs = [0.0]
    ys = [1.0]
    cens_t = []
    cens_s = []
    for u in uniq:
        mask = (t == u)
        d = int(np.sum(e[mask] == 1))
        c = int(np.sum(e[mask] == 0))
        if d > 0:
            surv *= (1.0 - d / n_risk)
            xs.append(float(u))
            ys.append(float(surv))
        if c > 0:
            cens_t.append(float(u))
            cens_s.append(float(surv))
        n_risk -= (d + c)
    if xs[-1] < float(t[-1]):
        xs.append(float(t[-1]))
        ys.append(float(surv))
    med = None
    for xi, yi in zip(xs, ys):
        if yi <= 0.5:
            med = xi
            break
    return xs, ys, cens_t, cens_s, med

def km_band(times, events, alpha=.05):
    """Survival with log(-log) Greenwood limits at each event time, and the median with its CI."""
    t = np.unique(times[events == 1])
    risk = np.array([(times >= u).sum() for u in t], dtype=float)
    d = np.array([((times == u) & (events == 1)).sum() for u in t], dtype=float)
    s = np.cumprod(1 - d / risk) if len(t) else np.array([])
    with np.errstate(divide='ignore', invalid='ignore'):
        se = np.sqrt(np.cumsum(d / (risk * (risk - d)))) / np.abs(np.log(s))
        z = stats.norm.ppf(1 - alpha / 2)
        lo, hi = s ** np.exp(z * se), s ** np.exp(-z * se)
    lo, hi = np.where(np.isfinite(lo), lo, 0.), np.where(np.isfinite(hi), hi, 0.)
    def first(v):
        i = np.where(v <= .5 + 1e-12)[0]
        return float(t[i[0]]) if len(i) else None
    return t, s, lo, hi, first(s), first(lo), first(hi)

def surv_at(times, events, when, alpha=.05):
    t, s, lo, hi, *_ = km_band(times, events, alpha)
    i = np.searchsorted(t, when, side='right') - 1
    est = (1., 1., 1.) if i < 0 else (float(s[i]), float(lo[i]), float(hi[i]))
    return [*est, int((times >= when).sum())]

def logrank_test(groups_te, weight='logrank'):
    # groups_te: list of (name, times_arr, events_arr)
    k = len(groups_te)
    all_t = np.concatenate([g[1] for g in groups_te])
    all_e = np.concatenate([g[2] for g in groups_te])
    event_times = np.unique(all_t[all_e == 1])
    if len(event_times) == 0:
        raise ValueError('事件發生次數為 0，無法進行 Log-rank 檢定。')
    O = np.zeros(k)
    E = np.zeros(k)
    V = np.zeros((k, k))
    peto = 1.0
    for ut in event_times:
        n_i = np.array([np.sum(g[1] >= ut) for g in groups_te], dtype=float)
        d_i = np.array([np.sum((g[1] == ut) & (g[2] == 1)) for g in groups_te], dtype=float)
        N = np.sum(n_i)
        D = np.sum(d_i)
        if N <= 1 or D == 0:
            continue
        peto *= 1 - D / (N + 1)
        w = {'wilcoxon': N, 'tarone': math.sqrt(N), 'peto': peto}.get(weight, 1.0)
        O += w * d_i
        E += w * n_i * (D / N)
        factor = w * w * D * (N - D) / (N * N * (N - 1))
        for i in range(k):
            for j in range(k):
                if i == j:
                    V[i, j] += n_i[i] * (N - n_i[i]) * factor
                else:
                    V[i, j] -= n_i[i] * n_i[j] * factor
    diff = (O - E)[:-1]
    V_sub = V[:-1, :-1]
    try:
        chi2 = float(diff @ np.linalg.pinv(V_sub) @ diff)
    except Exception:
        raise ValueError('Log-rank 共變異矩陣奇異，無法計算檢定統計量。')
    df = k - 1
    p = float(stats.chi2.sf(chi2, df))
    return chi2, df, p, O, E

def time_points(groups, opts):
    pts = numlist(opts.get('timepoints'))
    if any(v < 0 for v in pts) or len(pts) > 12: raise ValueError('請輸入最多 12 個非負的時間點。')
    if not pts: return []
    return [table('特定時間點存活率', ['組別', '時間', '存活率', '95% CI 下限', '95% CI 上限', '仍在追蹤人數'], [[g, v, *surv_at(t, e, v)] for g, t, e in groups for v in pts])]

def compute_roc(scores, y_bin):
    pos = np.sum(y_bin == 1)
    neg = np.sum(y_bin == 0)
    if pos == 0 or neg == 0:
        raise ValueError('二元結局必須同時包含陽性與陰性觀察值。')
    order = np.argsort(-scores)
    s_sorted = scores[order]
    y_sorted = y_bin[order]
    distinct = np.where(np.diff(s_sorted))[0]
    thresh_idx = np.r_[distinct, len(y_sorted) - 1]
    tps = np.cumsum(y_sorted)[thresh_idx]
    fps = (1 + thresh_idx) - tps
    tpr = np.r_[0.0, tps / pos]
    fpr = np.r_[0.0, fps / neg]
    thresholds = np.r_[np.inf, s_sorted[thresh_idx]]
    auc = float(np.trapz(tpr, fpr))
    # Hanley-McNeil SE
    q1 = auc / (2 - auc)
    q2 = (2 * auc * auc) / (1 + auc)
    se = math.sqrt((auc * (1 - auc) + (pos - 1) * (q1 - auc * auc) + (neg - 1) * (q2 - auc * auc)) / (pos * neg))
    youden = tpr - fpr
    best_i = int(np.argmax(youden))
    return fpr, tpr, thresholds, auc, se, float(thresholds[best_i]), float(tpr[best_i]), float(1 - fpr[best_i]), float(youden[best_i])

def fit_cox(r):
    from statsmodels.duration.hazard_regression import PHReg
    from statsmodels.tools.sm_exceptions import ConvergenceWarning
    x, y, event = r['x'], r['y'], r['eventVal']
    terms = r.get('terms', [])
    if not terms: raise ValueError('請至少選擇一個共變數。')
    strata = (r.get('p') or {}).get('strata') or None
    names = [t['name'] for t in terms]
    if strata in (x, y, *names): raise ValueError('分層變數不可與時間、事件或共變數相同。')
    a, removed = data_for([x, y] + names + ([strata] if strata else []), r.get('missing','drop'))
    times = numeric(a[x])
    status = (a[y].astype(str) == event).to_numpy(dtype=int)
    if np.any(times < 0) or not status.sum(): raise ValueError('請檢查時間是否非負，並確認有觀察到指定事件。')
    labels, columns = [], []
    for t in terms:
        key = t['name']
        if t['ref'] is None:
            columns.append(numeric(a[key]))
            labels.append(key)
        else:
            values = a[key].astype(str)
            levels = level_order(key, values)
            if len(levels)<2 or t['ref'] not in levels:
                raise ValueError(f'{key} 缺少參照組或可比較的組別。')
            for level in levels:
                if level != t['ref']:
                    columns.append((values == level).to_numpy(dtype=float))
                    labels.append(f"{key}: {level} vs {t['ref']}")
    z = np.column_stack(columns)
    sd = z.std(axis=0)
    if np.any(sd==0) or status.sum() <= len(labels):
        raise ValueError('共變數為常數或事件數不足，請減少變數或增加資料。')
    z = (z-z.mean(axis=0))/sd
    if np.linalg.matrix_rank(z)<len(labels): raise ValueError('共變數存在完全共線性，請移除重複資訊。')
    try:
        with warnings.catch_warnings(), np.errstate(over='raise', invalid='raise', divide='raise'):
            warnings.simplefilter('error', ConvergenceWarning)
            model = PHReg(times, z, status=status, ties='efron', strata=a[strata].astype(str).to_numpy() if strata else None)
            fit = model.fit(disp=False, maxiter=100)
            beta, se = fit.params/sd, fit.bse/sd
            limits = np.exp(fit.conf_int(alpha=.05)/sd[:,None])
            hr = np.exp(beta)
            if not np.isfinite(np.r_[hr, limits.ravel(), se, fit.pvalues]).all() or (limits<=0).any() or (se<=0).any() or np.max(abs(model.score(fit.params)))>1e-4:
                raise FloatingPointError()
    except (FloatingPointError, np.linalg.LinAlgError, ConvergenceWarning, OverflowError):
        raise ValueError('Cox 模型未穩定收斂，請檢查完全分離、共線性或事件數。')
    rows = [[label, beta[i], se[i], hr[i], *limits[i], fit.pvalues[i]] for i,label in enumerate(labels)]
    notes = [f'{x} 為時間，{y} = {event} 為事件，其餘為右設限。採 Efron 法處理同時事件，報告雙尾 Wald 檢定及 95% CI。', '連續變數以每增加 1 單位解讀。請另行檢查比例風險假設。']
    if status.sum()<10*len(labels): notes.append('相對於估計參數，事件數偏少，估計可能不穩定。')
    if strata: notes.insert(1, f'以「{strata}」分層，各層有各自的基準風險。')
    return a, removed, int(status.sum()), rows, notes, (status, z, model, fit, labels, strata)


def draw_forest(ax, fig, rows, r, size, color):
    count = len(rows)
    labels = r.get('forestLabels', [])
    def auto_name(text):
        if ' vs ' not in text or ': ' not in text: return wrap_label(text, 26)
        head, rest = text.split(': ', 1)
        return '\n'.join([wrap_label(head, 34), *(rest.split(' vs ', 1)[0:1]), 'vs ' + rest.split(' vs ', 1)[1]])
    names = [wrap_label(labels[i], 26) if i<len(labels) and labels[i] else auto_name(row[0]) for i,row in enumerate(rows)]
    height = max(fig.get_figheight(), 1.7 + sum(1+n.count('\n') for n in names)*size*.034)
    if height > 22: raise ValueError('森林圖過高，請縮小字級或減少變數。')
    fig.set_size_inches(max(5,fig.get_figwidth()), height)
    ax.axvline(1, linestyle='--', linewidth=1, color='#777777')
    ax.set_xscale('log')
    for i, (_, _, _, hr, lo, hi, p) in enumerate(rows):
        ax.errorbar(hr,i,xerr=[[hr-lo],[hi-hr]],fmt='s',color=color,
                    ms=r['markerSize'],lw=r['lineWidth'],capsize=3)
        if r['showStats']:
            ax.text(1.04,i,f'{hr:.3g} ({lo:.3g}–{hi:.3g})' + ('   '+fmt_p(p) if r['showP'] else ''),
                    transform=ax.get_yaxis_transform(),va='center',fontsize=r['statSize'])
    left = min(1, min(row[4] for row in rows))
    right = max(1, max(row[5] for row in rows))
    margin = max(.03, math.log(right/left)*.09)
    ax.set_xlim(left*math.exp(-margin), right*math.exp(margin))
    ticks = np.unique(np.r_[np.geomspace(left,right,5),1.])
    ticks = [v for v in ticks if v==1 or abs(math.log(v))>margin*1.4]
    ax.set_xticks(ticks, [f'{v:.3g}' for v in ticks])
    ax.xaxis.set_minor_locator(ticker.NullLocator())
    ax.set_yticks(range(count), names)
    ax.set_ylim(count-.4,-.6)
    ax.set_xlabel(r.get('xlabel') or 'Hazard ratio (95% CI)')
    ax.set_ylabel(r.get('ylabel') or '')
    ax.set_title(r.get('title') or 'Cox proportional hazards')
    sns.despine(ax=ax, left=True)


def draw_risk(ax, groups, r):
    lo, hi = ax.get_xlim()
    ticks = [t for t in ax.get_xticks() if lo<=t<=hi and t>=0]
    if not ticks: raise ValueError('目前範圍沒有風險表刻度，請調整 X 軸。')
    spacing = max(r['riskSize'],r['groupSize'])*1.65
    offset = (r['tickSize']+r['axisSize'])*1.6+20
    def label(x, y, title, pt, align='center', color='#222222'):
        ax.annotate(title, xy=(x,0), xycoords=ax.get_xaxis_transform(),
                    xytext=(0,-y), textcoords='offset points', ha=align, va='top',
                    fontsize=pt, color=color, annotation_clip=False)
    label(lo,offset,r['riskTitle'] or 'Number at risk',r['riskTitleSize'],'left')
    for i,(name,times,_) in enumerate(groups):
        line = offset+r['riskTitleSize']*1.6+i*spacing
        label(lo,line,str(name)+'    ',r['groupSize'],'right',r['colors'][i%len(r['colors'])])
        for t in ticks:
            label(t,line,str(int(np.count_nonzero(times>=t-1e-12*max(1,abs(t))))),r['riskSize'])



def band(ax, times, events, color):
    t, _, lo, hi, *_ = km_band(times, events)
    if len(t):
        end = max(float(np.max(times)), t[-1])
        ax.fill_between(np.r_[0, t, end], np.r_[1, lo, lo[-1]], np.r_[1, hi, hi[-1]], step='post', color=color, alpha=.15, lw=0)

def analyze(r):
    method = r['method']
    x = r['x']
    y = r.get('y')
    alpha = float(r.get('alpha', .05))
    miss = r.get('missing', 'drop')
    alt = (r.get('p') or {}).get('alt') or 'two-sided'
    if alt not in ALT_NAME: raise ValueError('對立假設設定無效。')

    if method == 'descriptive':
        a, removed = data_for([x], miss)
        vals = desc(a[x])
        summary = f"{x} (n = {vals[0]}): M = {vals[1]:.2f}, SD = {vals[2]:.2f}, Mdn = {vals[3]:.2f} (IQR {vals[4]:.2f}–{vals[5]:.2f})" if vals[2] is not None else f"{x} (n = {vals[0]}): M = {vals[1]:.2f}"
        return result('描述性統計', len(a), removed, list(zip(DESC_HEADERS, vals)), notes=['SD 使用樣本標準差（n−1）；四分位數使用線性插值。'], summary=summary)

    if method == 'normality':
        a, removed = data_for([x], miss)
        arr = numeric(a[x])
        n = len(arr)
        if n < 3: raise ValueError('常態性檢定至少需要 3 筆有效數據。')
        skew = float(stats.skew(arr, bias=False))
        kurt = float(stats.kurtosis(arr, bias=False))
        metrics = [('n', n), ('偏態 Skewness', skew), ('峰態 Kurtosis', kurt)]
        notes = []
        if n <= 5000:
            w, p = stats.shapiro(arr)
            metrics = [('Shapiro-Wilk W', w), ('p', p), *metrics]
            notes.append('Shapiro-Wilk 檢定：p ≥ α 代表未顯著偏離常態（可用參數檢定）；p < α 代表顯著偏離常態（建議改用無母數檢定）。')
            summary = f"Shapiro-Wilk W = {w:.4f}, {fmt_p(p)} (n = {n}, skew = {skew:.2f}, kurt = {kurt:.2f})"
        else:
            k2, p = stats.normaltest(arr)
            metrics = [("D'Agostino K²", k2), ('p', p), *metrics]
            notes.append("樣本數超過 5,000，改採 D'Agostino-Pearson 常態性檢定。")
            summary = f"D'Agostino K² = {k2:.2f}, {fmt_p(p)} (n = {n})"
        return result('常態性檢定（Normality Test）', n, removed, metrics, [table('分布摘要', DESC_HEADERS, [desc(a[x])])], notes, p, alpha, summary=summary)

    if method in ('paired_t', 'wilcoxon'):
        a, removed = data_for([x, y], miss)
        u, v = numeric(a[x]), numeric(a[y])
        n = len(a)
        if n < 3: raise ValueError('成對樣本檢定至少需要 3 對有效數據。')
        diff = u - v
        tbl = [table('成對變項描述性統計', ['欄位', *DESC_HEADERS], [[x, *desc(a[x])], [y, *desc(a[y])], ['差值 (X−Y)', *desc(pd.Series(diff, name='差值'))]])]
        if method == 'paired_t':
            sd = float(np.std(diff, ddof=1))
            if sd == 0: raise ValueError('成對差值全為零，無法進行成對 t 檢定。')
            t, p = stats.ttest_rel(u, v, alternative=alt)
            md = float(np.mean(diff))
            se = sd / math.sqrt(n)
            crit = stats.t.ppf(1 - alpha / 2, n - 1)
            dz = md / sd
            ci_lo, ci_hi = md - crit * se, md + crit * se
            summary = f"Paired t({n-1}) = {t:.2f}, {fmt_p(p)}, ΔM = {md:.2f}, {100*(1-alpha):g}% CI [{ci_lo:.2f}, {ci_hi:.2f}], dz = {dz:.2f}"
            return result('成對樣本 t 檢定（Paired t-test）' + ALT_NAME[alt], n, removed, [('t', t), ('df', n - 1), ('p', p), ('平均差', md), ("Cohen's dz", dz)], tbl + [table(f'{100*(1-alpha):g}% 信賴區間', ['平均差下限', '平均差上限'], [[ci_lo, ci_hi]])], ['假設成對差值近似常態分布；若差值明顯偏態，建議改用 Wilcoxon 符號等級檢定。'], p, alpha, summary=summary)
        nz = diff[diff != 0]
        if len(nz) == 0: raise ValueError('所有配對差值皆為 0，無法進行 Wilcoxon 檢定。')
        w, p = stats.wilcoxon(u, v, alternative=alt)
        mdn = float(np.median(diff))
        summary = f"Wilcoxon W = {w:.1f}, {fmt_p(p)}, Mdn diff = {mdn:.2f} (n = {n})"
        return result('Wilcoxon 符號等級檢定（成對無母數）' + ALT_NAME[alt], n, removed, [('W', w), ('p', p), ('中位數差', mdn), ('非零對數', len(nz))], tbl, ['無母數成對比較，不要求差值服從常態分布。'], p, alpha, summary=summary)

    if method in ('welch', 'mannwhitney', 'anova', 'welch_anova', 'kruskal'):
        a, removed = data_for([x, y], miss)
        numeric(a[x])
        a[y] = a[y].astype(str)
        excluded = 0
        if method in ('welch', 'mannwhitney'):
            g1, g2 = r.get('groupA'), r.get('groupB')
            if not g1 or not g2 or g1 == g2:
                raise ValueError('雙組比較需要兩個不同組別。')
            b = a[a[y].isin([g1, g2])]
            excluded = len(a) - len(b)
            a = b
            groups = [(g1, a.loc[a[y] == g1, x]), (g2, a.loc[a[y] == g2, x])]
        else:
            sel_groups = r.get('groups')
            if sel_groups:
                b = a[a[y].isin(sel_groups)]
                excluded = len(a) - len(b)
                a = b
            groups = [(g, s[x]) for g, s in split_groups(a, y)]

        if len(groups) < 2 or len(groups) > 30:
            raise ValueError('分析需要 2–30 個有效獨立組別。')
        small = [f'{g} (n={len(s)})' for g, s in groups if len(s) < 2]
        if small:
            raise ValueError(f'以下組別有效數據不足兩筆，請排除或合併後再分析：{"、".join(small[:8])}{"…" if len(small) > 8 else ""}。')

        arr = [numeric(s) for _, s in groups]
        gnames = [g for g, _ in groups]
        tbl = [table('各組描述性統計', [y, *DESC_HEADERS], [[g, *desc(s)] for g, s in groups])]

        if method == 'welch':
            v1, v2 = [np.var(v, ddof=1) / len(v) for v in arr]
            if v1 + v2 == 0: raise ValueError('兩組皆無變異，無法進行 Welch t 檢定。')
            t, p = stats.ttest_ind(*arr, equal_var=False, alternative=alt)
            df = (v1 + v2) ** 2 / (v1 * v1 / (len(arr[0]) - 1) + v2 * v2 / (len(arr[1]) - 1))
            diff = np.mean(arr[0]) - np.mean(arr[1])
            se = np.sqrt(v1 + v2)
            crit = stats.t.ppf(1 - alpha / 2, df)
            ci_lo, ci_hi = diff - crit * se, diff + crit * se
            summary = f"Welch's t({df:.2f}) = {t:.2f}, {fmt_p(p)}, ΔM = {diff:.2f}, {100*(1-alpha):g}% CI [{ci_lo:.2f}, {ci_hi:.2f}]"
            return result('Welch 獨立樣本 t 檢定' + ALT_NAME[alt], len(a), removed, [('t', t), ('df', df), ('p', p), ('平均差', diff)], tbl + [table(f'{100*(1-alpha):g}% 信賴區間', ['平均差下限', '平均差上限'], [[ci_lo, ci_hi]])], ['假設兩組獨立，樣本來自近似常態群體（或有足夠樣本）。未要求等變異。'], p, alpha, excluded, summary)

        if method == 'mannwhitney':
            u, p = stats.mannwhitneyu(arr[0], arr[1], alternative=alt)
            n1, n2 = len(arr[0]), len(arr[1])
            r_rb = 1 - (2 * u) / (n1 * n2)
            mdiff = np.median(arr[0]) - np.median(arr[1])
            summary = f"Mann-Whitney U = {u:.1f}, {fmt_p(p)}, r = {abs(r_rb):.2f} ({gnames[0]} Mdn = {np.median(arr[0]):.2f} vs {gnames[1]} Mdn = {np.median(arr[1]):.2f})"
            return result('Mann-Whitney U 檢定' + ALT_NAME[alt], len(a), removed, [('U', u), ('p', p), ('中位數差', mdiff), ('Rank-biserial r', r_rb)], tbl, ['無母數檢定，不要求常態分布，適合偏態或含離群值的獨立兩組比較。'], p, alpha, excluded, summary)

        if method == 'kruskal':
            h, p = stats.kruskal(*arr)
            df = len(arr) - 1
            n_tot = sum(len(v) for v in arr)
            eps2 = max(0.0, (h - df) / (n_tot - len(arr))) if n_tot > len(arr) else 0.0
            if len(arr) >= 2 and len(arr) <= 12:
                pairs, raw_p = [], []
                for i in range(len(arr)):
                    for j in range(i + 1, len(arr)):
                        u_ij, p_ij = stats.mannwhitneyu(arr[i], arr[j], alternative='two-sided')
                        pairs.append((gnames[i], gnames[j], float(np.median(arr[i]) - np.median(arr[j])), float(u_ij), float(p_ij)))
                        raw_p.append(float(p_ij))
                adj_p = holm_adjust(raw_p)
                ph_rows = [[g1, g2, md, u_ij, rp, float(ap), '顯著' if ap < alpha else '不顯著'] for (g1, g2, md, u_ij, rp), ap in zip(pairs, adj_p)]
                tbl.append(table('事後兩兩比較（Mann-Whitney U + Holm 校正）', ['組別 A', '組別 B', '中位數差', 'U', '原始 p', '校正 p', '判定'], ph_rows))
            summary = f"Kruskal-Wallis H({df}) = {h:.2f}, {fmt_p(p)}, ε² = {eps2:.2f}"
            return result('Kruskal-Wallis 檢定（無母數多組）', len(a), removed, [('H', h), ('df', df), ('p', p), ('ε²', eps2)], tbl, ['無母數多組比較，不要求常態分布或等變異；已附 Holm 校正兩兩事後比較。'], p, alpha, excluded, summary)

        if method == 'welch_anova':
            k = len(arr)
            ns = np.array([len(v) for v in arr], dtype=float)
            means = np.array([np.mean(v) for v in arr], dtype=float)
            variances = np.array([np.var(v, ddof=1) for v in arr], dtype=float)
            if np.any(variances <= 0):
                raise ValueError('部分組別變異數為零，無法計算 Welch ANOVA。')
            w = ns / variances
            W = np.sum(w)
            m_bar = np.sum(w * means) / W
            num = np.sum(w * (means - m_bar) ** 2) / (k - 1)
            lam = np.sum(((1 - w / W) ** 2) / (ns - 1))
            den = 1 + (2 * (k - 2) / (k * k - 1)) * lam
            f_val = float(num / den)
            df1 = k - 1
            df2 = float((k * k - 1) / (3 * lam))
            p = float(stats.f.sf(f_val, df1, df2))
            ph = []
            for i in range(k):
                for j in range(i + 1, k):
                    vi, vj = variances[i] / ns[i], variances[j] / ns[j]
                    se = math.sqrt((vi + vj) / 2)
                    dof = (vi + vj) ** 2 / (vi ** 2 / (ns[i] - 1) + vj ** 2 / (ns[j] - 1))
                    md = means[i] - means[j]
                    half = float(stats.studentized_range.ppf(1 - alpha, k, dof)) * se
                    pg = float(stats.studentized_range.sf(abs(md) / se, k, dof))
                    ph.append([gnames[i], gnames[j], md, md - half, md + half, pg, '顯著' if pg < alpha else '不顯著'])
            if k <= 12: tbl.append(table('事後多重比較（Games-Howell）', ['組別 A', '組別 B', '平均差 (A−B)', 'CI 下限', 'CI 上限', '校正 p', '判定'], ph))
            summary = f"Welch's ANOVA F({df1}, {df2:.2f}) = {f_val:.2f}, {fmt_p(p)}"
            return result('Welch 單因子 ANOVA（不等變異）', len(a), removed, [('Welch F', f_val), ('df 1', df1), ('df 2', df2), ('p', p)], tbl, ['不要求各組變異數相等，當 Levene 檢定顯著時可替代傳統 ANOVA。'], p, alpha, excluded, summary)

        allv = np.concatenate(arr)
        grand = np.mean(allv)
        ssb = sum(len(v) * (np.mean(v) - grand) ** 2 for v in arr)
        ssw = sum(np.sum((v - np.mean(v)) ** 2) for v in arr)
        dfb = len(arr) - 1
        dfw = len(allv) - len(arr)
        if ssw <= 0: raise ValueError('組內變異為零，無法定義有限 F 統計量。')
        f, p = stats.f_oneway(*arr)
        levene = stats.levene(*arr, center='median').pvalue
        eta2 = ssb / (ssb + ssw)
        notes = ['假設觀察值獨立、各組殘差近似常態且變異數相等；已附 Tukey HSD 事後多重比較。']
        if np.isfinite(levene) and levene < alpha:
            notes.append('Levene 中位數檢定提示等變異假設可能不成立，建議改用 Welch ANOVA 或 Kruskal-Wallis 檢定。')
        tbl.append(table('ANOVA 表', ['來源', 'SS', 'df', 'MS', 'F', 'p'], [['Between', ssb, dfb, ssb / dfb, f, p], ['Within', ssw, dfw, ssw / dfw, None, None], ['Total', ssb + ssw, dfb + dfw, None, None, None]]))
        if 2 <= len(arr) <= 12:
            try:
                tk = stats.tukey_hsd(*arr)
                ci = tk.confidence_interval(confidence_level=1 - alpha)
                ph_rows = []
                for i in range(len(arr)):
                    for j in range(i + 1, len(arr)):
                        pij = float(tk.pvalue[i, j])
                        ph_rows.append([gnames[i], gnames[j], float(tk.statistic[i, j]), float(ci.low[i, j]), float(ci.high[i, j]), pij, '顯著' if pij < alpha else '不顯著'])
                tbl.append(table('事後多重比較（Tukey HSD）', ['組別 A', '組別 B', '平均差 (A−B)', 'CI 下限', 'CI 上限', '校正 p', '判定'], ph_rows))
            except Exception:
                pass
        summary = f"One-way ANOVA F({dfb}, {dfw}) = {f:.2f}, {fmt_p(p)}, η² = {eta2:.2f}"
        return result('One-way ANOVA', len(a), removed, [('F', f), ('df 1', dfb), ('df 2', dfw), ('p', p), ('η²', eta2), ('Levene p', levene)], tbl, notes, p, alpha, excluded, summary)

    if method == 'pearson':
        a, removed = data_for([x, y], miss)
        u, v = numeric(a[x]), numeric(a[y])
        n = len(a)
        if n < 3 or np.ptp(u) == 0 or np.ptp(v) == 0: raise ValueError('Pearson 相關需要至少三對資料，且兩欄皆須有變異。')
        rr = stats.pearsonr(u, v)
        ci = rr.confidence_interval(confidence_level=1 - alpha)
        summary = f"Pearson r({n-2}) = {rr.statistic:.2f}, {fmt_p(rr.pvalue)}, r² = {rr.statistic**2:.2f}, {100*(1-alpha):g}% CI [{ci.low:.2f}, {ci.high:.2f}]"
        return result('Pearson 相關分析（雙尾）', n, removed, [('r', rr.statistic), ('p', rr.pvalue), ('n', n), ('r²', rr.statistic ** 2)], [table(f'{100*(1-alpha):g}% 信賴區間', ['下限', '上限'], [[ci.low, ci.high]])], ['假設觀察對獨立，推論需合理的線性及分布條件；若含極端離群值，建議改用 Spearman 等級相關。'], rr.pvalue, alpha, summary=summary)

    if method == 'spearman':
        a, removed = data_for([x, y], miss)
        u, v = numeric(a[x]), numeric(a[y])
        n = len(a)
        if n < 3 or np.ptp(u) == 0 or np.ptp(v) == 0: raise ValueError('Spearman 相關需要至少三對資料，且兩欄皆須有變異。')
        rr = stats.spearmanr(u, v)
        summary = f"Spearman ρ(n = {n}) = {rr.statistic:.2f}, {fmt_p(rr.pvalue)}"
        return result('Spearman 等級相關分析（雙尾無母數）', n, removed, [('ρ', rr.statistic), ('p', rr.pvalue), ('n', n)], [], ['衡量單調關聯性，對偏態分布與極端離群值較具穩健性；相關不代表因果。'], rr.pvalue, alpha, summary=summary)

    if method == 'linreg':
        a, removed = data_for([x, y], miss)
        u, v = numeric(a[x]), numeric(a[y])
        n = len(a)
        if n < 3 or np.ptp(u) == 0 or np.ptp(v) == 0: raise ValueError('線性迴歸至少需要 3 筆有變異的配對資料。')
        lr = stats.linregress(u, v)
        crit = stats.t.ppf(1 - alpha / 2, n - 2)
        ci_lo, ci_hi = lr.slope - crit * lr.stderr, lr.slope + crit * lr.stderr
        tbl = [table('迴歸係數表（Y = β₀ + β₁X）', ['參數', '估計值', '標準誤 SE', '95% CI 下限', '95% CI 上限', 'p'], [
            ['截距 β₀', lr.intercept, lr.intercept_stderr, lr.intercept - crit * lr.intercept_stderr, lr.intercept + crit * lr.intercept_stderr, None],
            [f'斜率 β₁ ({x})', lr.slope, lr.stderr, ci_lo, ci_hi, lr.pvalue],
        ])]
        summary = f"Linear regression ({y} ~ {x}): β₁ = {lr.slope:.3f} ({100*(1-alpha):g}% CI [{ci_lo:.3f}, {ci_hi:.3f}]), R² = {lr.rvalue**2:.3f}, {fmt_p(lr.pvalue)}"
        return result('簡單線性迴歸（Linear Regression）', n, removed, [('斜率 β₁', lr.slope), ('截距 β₀', lr.intercept), ('R²', lr.rvalue ** 2), ('p', lr.pvalue)], tbl, ['以最小平方法配適 Y ~ X；請透過散布圖檢視線性關係與離群值影響。'], lr.pvalue, alpha, summary=summary)

    if method == 'logreg':
        a, removed = data_for([x, y], miss)
        u = numeric(a[x])
        ev = r.get('eventVal')
        ys = a[y].astype(str)
        cats = list(dict.fromkeys(ys.tolist()))
        if len(cats) != 2: raise ValueError('二元羅吉斯迴歸的結局欄位必須剛好有 2 個類別。')
        if not ev or ev not in cats: ev = cats[1]
        y_bin = (ys == ev).astype(float).to_numpy()
        n = len(u)
        if n < 10 or np.sum(y_bin) < 2 or np.sum(1 - y_bin) < 2:
            raise ValueError('二元羅吉斯迴歸需要足夠樣本且兩類各至少 2 筆。')
        u_mean, u_std = float(np.mean(u)), float(np.std(u, ddof=1))
        if u_std == 0: raise ValueError('預測變項無變異，無法配適羅吉斯迴歸。')
        us = (u - u_mean) / u_std
        X = np.column_stack([np.ones(n), us])
        def nll(b):
            z = np.clip(X @ b, -30, 30)
            return float(np.sum(np.log1p(np.exp(z)) - y_bin * z))
        def grad(b):
            z = np.clip(X @ b, -30, 30)
            pr = 1.0 / (1.0 + np.exp(-z))
            return X.T @ (pr - y_bin)
        opt = optimize.minimize(nll, np.zeros(2), jac=grad, method='BFGS')
        if not opt.success: raise ValueError('羅吉斯迴歸未收斂（可能存在完全分離現象）。')
        b_std = opt.x
        b1 = float(b_std[1] / u_std)
        b0 = float(b_std[0] - b1 * u_mean)
        z_hat = np.clip(b0 + b1 * u, -30, 30)
        p_hat = 1.0 / (1.0 + np.exp(-z_hat))
        W = p_hat * (1.0 - p_hat)
        X_raw = np.column_stack([np.ones(n), u])
        info = X_raw.T @ (W[:, None] * X_raw)
        cov = np.linalg.pinv(info)
        se0, se1 = math.sqrt(max(cov[0, 0], 1e-18)), math.sqrt(max(cov[1, 1], 1e-18))
        wald_z = b1 / se1
        p_val = float(2 * stats.norm.sf(abs(wald_z)))
        z_crit = stats.norm.ppf(1 - alpha / 2)
        or_val = math.exp(np.clip(b1, -20, 20))
        or_lo = math.exp(np.clip(b1 - z_crit * se1, -20, 20))
        or_hi = math.exp(np.clip(b1 + z_crit * se1, -20, 20))
        tbl = [table(f'羅吉斯迴歸係數（事件 = {ev}）', ['參數', 'β', 'SE', 'Wald z', 'Odds Ratio', f'{100*(1-alpha):g}% CI 下限', f'{100*(1-alpha):g}% CI 上限', 'p'], [
            ['截距', b0, se0, b0 / se0, None, None, None, float(2 * stats.norm.sf(abs(b0 / se0)))],
            [x, b1, se1, wald_z, or_val, or_lo, or_hi, p_val],
        ])]
        summary = f"Logistic regression ({y}={ev} ~ {x}): OR = {or_val:.3f} ({100*(1-alpha):g}% CI [{or_lo:.3f}, {or_hi:.3f}]), {fmt_p(p_val)}"
        return result('二元羅吉斯迴歸（Logistic Regression）', n, removed, [('Odds Ratio', or_val), ('OR 下限', or_lo), ('OR 上限', or_hi), ('p', p_val)], tbl, [f'以「{y} = {ev}」為陽性事件（共 {int(np.sum(y_bin))} 筆）；OR 代表 {x} 每增加 1 單位的勝算比。'], p_val, alpha, summary=summary)

    if method == 'cox':
        a, removed, events, rows, notes, parts = fit_cox(r)
        tables = [table('風險比與信賴區間',['變數 / 比較','β','SE','HR','95% CI 下限','95% CI 上限','p'],rows)]
        if len(r['terms']) > 1:
            tables[0]['title'] = '調整後風險比（多變項模型）'
            crude = []
            for t in r['terms']:
                try: crude += [[q[0], *q[3:]] for q in fit_cox({**r, 'terms': [t]})[3]]
                except ValueError as exc: crude.append([t['name'], None, None, None, str(exc)])
            tables.append(table('單變項風險比（各自配適）', ['變數 / 比較', 'HR', '95% CI 下限', '95% CI 上限', 'p'], crude))
        tables += cox_extras(a, x, *parts)
        head = [('事件數',events),('設限數',len(a)-events)]
        one = rows[0]
        text = f'Cox PH (Efron), n = {len(a)}, events = {events}. ' + '; '.join(f'{q[0]}: HR = {q[3]:.3f} (95% CI {q[4]:.3f}–{q[5]:.3f}), {fmt_p(q[6])}' for q in rows)
        if len(rows) == 1: head = [('HR',one[3]),('95% CI 下限',one[4]),('95% CI 上限',one[5]),('p',one[6]),*head]
        else: head.append(('模型參數',len(rows)))
        return result('Cox 比例風險迴歸',len(a),removed,head,tables,notes,summary=text)

    if method == 'km':
        group_col = r.get('groupCol') or ''
        cols = [x, y, group_col] if group_col and group_col not in (x, y) else [x, y]
        a, removed = data_for(cols, miss)
        times = numeric(a[x])
        if np.any(times < 0): raise ValueError('存活時間欄位不可包含負值。')
        ys = a[y].astype(str)
        ev = r.get('eventVal')
        cats = list(dict.fromkeys(ys.tolist()))
        if ev not in cats: raise ValueError('選定的事件值未出現在有效資料中。')
        events = (ys == ev).astype(int).to_numpy()
        if group_col and group_col in a.columns:
            a[group_col] = a[group_col].astype(str)
            grp_list = []
            sum_rows = []
            for g, sub in split_groups(a, group_col):
                t_g = numeric(sub[x])
                e_g = (sub[y].astype(str) == ev).astype(int).to_numpy()
                _, _, _, _, med, mlo, mhi = km_band(t_g, e_g)
                grp_list.append((g, t_g, e_g))
                sum_rows.append([g, len(t_g), int(np.sum(e_g)), int(len(t_g) - np.sum(e_g)), med, mlo, mhi])
            if len(grp_list) < 2 or len(grp_list) > 20:
                raise ValueError('存活分組比較需要 2–20 個組別。')
            opts = r.get('p') or {}
            weight = opts.get('weight') or 'logrank'
            wname = {'logrank': 'Log-rank', 'wilcoxon': 'Gehan-Breslow-Wilcoxon', 'tarone': 'Tarone-Ware', 'peto': 'Peto-Peto'}[weight]
            chi2, df, p, O, E = logrank_test(grp_list, weight)
            tbl = [table(f'各組存活摘要（事件 = {ev}）', [group_col, 'n', '事件數', '設限數', '中位存活時間', '95% CI 下限', '95% CI 上限'], sum_rows)]
            if len(grp_list) > 2:
                prs = [(u, v) for i, u in enumerate(grp_list) for v in grp_list[i + 1:]]
                got = []
                for u, v in prs:
                    try: got.append(logrank_test([u, v], weight))
                    except ValueError: got.append((None, None, 1.0))
                q = holm_adjust([g[2] for g in got])
                tbl.append(table(f'兩兩比較（{wname}，Holm 校正）', ['組別 A', '組別 B', 'χ²', '原始 p', '校正 p'], [[u[0], v[0], g[0], g[2], float(k)] for (u, v), g, k in zip(prs, got, q)]))
            tbl += time_points(grp_list, opts)
            summary = f"Kaplan-Meier {wname} test ({group_col}): χ²({df}) = {chi2:.2f}, {fmt_p(p)} (n = {len(a)}, events = {int(np.sum(events))})"
            return result(f'Kaplan-Meier 存活分析（{wname} 檢定）', len(a), removed, [(f'{wname} χ²', chi2), ('df', df), ('p', p), ('總事件數', int(np.sum(events)))], tbl, [f'以「{y} = {ev}」為事件發生，其餘視為右設限（censored）。中位存活時間為 — 表示存活率尚未降至 50%。'], p, alpha, summary=summary)
        _, _, _, _, med, mlo, mhi = km_band(times, events)
        tbl = [table(f'整體存活摘要（事件 = {ev}）', ['n', '事件數', '設限數', '中位存活時間', '95% CI 下限', '95% CI 上限'], [[len(times), int(np.sum(events)), int(len(times) - np.sum(events)), med, mlo, mhi]])] + time_points([('全體', times, events)], r.get('p') or {})
        summary = f"Kaplan-Meier (n = {len(times)}, events = {int(np.sum(events))}): Median survival = {f'{med:.2f}' if med is not None else 'Not reached'}"
        return result('Kaplan-Meier 整體存活分析', len(a), removed, [('樣本數 n', len(times)), ('事件數', int(np.sum(events))), ('設限數', int(len(times) - np.sum(events))), ('中位存活', med)], tbl, [f'以「{y} = {ev}」為事件發生；如需比較組間存活差異，請選擇分組欄位。'], None, alpha, summary=summary)

    if method == 'roc':
        a, removed = data_for([x, y], miss)
        scores = numeric(a[x])
        ys = a[y].astype(str)
        cats = list(dict.fromkeys(ys.tolist()))
        if len(cats) != 2: raise ValueError('ROC 分析的二元結局欄位必須剛好有 2 個類別。')
        ev = r.get('eventVal')
        if not ev or ev not in cats: ev = cats[1]
        y_bin = (ys == ev).astype(int).to_numpy()
        fpr, tpr, _, auc, se, best_t, sens, spec, youden = compute_roc(scores, y_bin)
        z_crit = stats.norm.ppf(1 - alpha / 2)
        ci_lo, ci_hi = max(0.0, auc - z_crit * se), min(1.0, auc + z_crit * se)
        z_auc = (auc - 0.5) / se if se > 0 else 0.0
        p_val = float(2 * stats.norm.sf(abs(z_auc)))
        tbl = [table(f'最佳切點（Youden Index，陽性 = {ev}）', ['最佳切點 Threshold', '敏感度 Sensitivity', '特異度 Specificity', 'Youden Index'], [[best_t, sens, spec, youden]])]
        summary = f"ROC ({x} predicting {y}={ev}): AUC = {auc:.3f} ({100*(1-alpha):g}% CI [{ci_lo:.3f}, {ci_hi:.3f}]), {fmt_p(p_val)}"
        return result('ROC 曲線與診斷效能（AUC）', len(a), removed, [('AUC', auc), ('95% CI 下限', ci_lo), ('95% CI 上限', ci_hi), ('p (vs 0.5)', p_val)], tbl, [f'以「{y} = {ev}」為陽性事件；若 AUC < 0.5 代表數值越低越傾向陽性，可切換事件類別。'], p_val, alpha, summary=summary)

    if method == 'chi':
        a, removed = data_for([x, y], miss)
        if a[x].nunique() > 50 or a[y].nunique() > 50: raise ValueError('類別數過多（上限各 50）；請選擇類別欄位。')
        ct = pd.crosstab(a[x].astype(str), a[y].astype(str))
        yates = bool((r.get('p') or {}).get('yates')) and ct.shape == (2, 2)
        if min(ct.shape) < 2: raise ValueError('卡方獨立性檢定需要至少 2×2 列聯表。')
        chi, p, df, expected = stats.chi2_contingency(ct, correction=yates)
        n = int(ct.values.sum())
        cramer = np.sqrt(chi / (n * min(ct.shape[0] - 1, ct.shape[1] - 1)))
        under = int((expected < 5).sum())
        pct = under / expected.size * 100
        notes = [f'使用 Pearson χ²（{"已" if yates else "不"}做 Yates 連續性校正）；觀察值須獨立。']
        metrics = [('χ²', chi), ('df', df), ('p', p), ('Cramér V', cramer)]
        if ct.shape == (2, 2):
            _, fisher_p = stats.fisher_exact(ct.values)
            metrics.append(('Fisher p', fisher_p))
            notes.append(f'2×2 列聯表已同步計算雙尾 Fisher 精確檢定（p = {fisher_p:.4g}）。')
        if expected.min() < 1 or pct > 20:
            notes.append(f'期望次數偏低：{under}/{expected.size} 格低於 5（{pct:.1f}%），最小 {expected.min():.3g}；漸近 p 值可能不可靠。')
        headers = [x + ' / ' + y, *ct.columns.tolist()]
        summary = f"χ²({df}, N = {n}) = {chi:.2f}, {fmt_p(p)}, Cramér's V = {cramer:.2f}"
        return result('Pearson 卡方獨立性檢定', n, removed, metrics, [table('觀察次數', headers, [[idx, *row] for idx, row in zip(ct.index, ct.values)]), table('期望次數', headers, [[idx, *row] for idx, row in zip(ct.index, expected)])], notes, p, alpha, summary=summary)

    raise ValueError('不支援的檢定。')

def bounded(r, k, lo, hi):
    v = float(r[k])
    if not math.isfinite(v) or v < lo or v > hi: raise ValueError(f'{k} 超出允許範圍。')
    return v

def wrap_label(text, width=38):
    if not text or '\n' in text or len(text) <= width:
        return text
    return textwrap.fill(text, width=width)

def plot(r):
    typ = r['type']
    x = r['x']
    y = r.get('y')
    miss = r.get('missing', 'drop')
    has_y = typ in ('box', 'scatter', 'violin', 'km', 'roc')
    font = r.get('font', 'DejaVu Sans')
    if font == 'custom':
        font_manager.fontManager.addfont('/customfont')
        font = font_manager.FontProperties(fname='/customfont').get_name()
    if not r.get('color', '').startswith('#') or len(r['color']) != 7: raise ValueError('無效色碼。')
    width = bounded(r, 'width', 3, 12)
    height = bounded(r, 'height', 3, 10)
    size = bounded(r, 'fontSize', 8, 30)
    dpi = int(bounded(r, 'dpi', 150, 600))
    color = r['color']
    show_points = bool(r.get('showPoints', False))

    plt.close('all')
    notes = []
    with plt.rc_context():
        sns.set_theme(style='ticks', context='paper', rc={
            'font.family': font, 'font.size': size, 'axes.labelsize': size,
            'axes.titlesize': size + 2, 'xtick.labelsize': size - 1, 'ytick.labelsize': size - 1,
            'svg.fonttype': 'path', 'figure.facecolor': 'white', 'axes.facecolor': 'white'
        })
        fig, ax = plt.subplots(figsize=(width, height))
        try:
            if typ == 'forest':
                a, removed, events, rows, extra, _ = fit_cox(r)
                notes.extend(extra[2:])
                draw_forest(ax,fig,rows,r,size,color)
            elif typ == 'km':
                group_col = r.get('groupCol') or ''
                cols = [x, y, group_col] if group_col and group_col not in (x, y) else [x, y]
                a, removed = data_for(cols, miss)
                times = numeric(a[x])
                if np.any(times < 0): raise ValueError('存活時間不可為負值。')
                ys = a[y].astype(str)
                cats = list(dict.fromkeys(ys.tolist()))
                ev = r.get('eventVal')
                if ev not in cats: raise ValueError('選定的事件值未出現在有效資料中。')
                palette = r['colors']
                if group_col and group_col in a.columns:
                    a[group_col] = a[group_col].astype(str)
                    grp_list = []
                    for idx, (g, sub) in enumerate(split_groups(a, group_col)):
                        t_g = numeric(sub[x])
                        e_g = (sub[y].astype(str) == ev).astype(int).to_numpy()
                        xs, s_y, ct, cs, _ = km_curve(t_g, e_g)
                        c_i = r['colorMap'].get(str(g),palette[idx % len(palette)])
                        ax.step(xs, s_y, where='post', color=c_i, lw=r['lineWidth'], label=f'{g} (n={len(t_g)})')
                        if r.get('showCI'): band(ax, t_g, e_g, c_i)
                        if ct: ax.scatter(ct, cs, marker='+', color=c_i, s=36, linewidths=1.2, zorder=3)
                        grp_list.append((g, t_g, e_g))
                    if len(grp_list) >= 2:
                        try:
                            _, _, p_lr, _, _ = logrank_test(grp_list)
                            if r['showP']:
                                ax.text(r['pX']/100, r['pY']/100, f'Log-rank {fmt_p(p_lr)}', transform=ax.transAxes, fontsize=r['statSize'], ha='right' if r['pX']>50 else 'left', va='top' if r['pY']>50 else 'bottom')
                        except ValueError as exc:
                            notes.append(str(exc))
                    ax.legend(frameon=False, fontsize=size - 1)
                else:
                    e_all = (ys == ev).astype(int).to_numpy()
                    grp_list = [('All',times,e_all)]
                    xs, s_y, ct, cs, _ = km_curve(times, e_all)
                    ax.step(xs, s_y, where='post', color=color, lw=r['lineWidth'], label=f'All (n={len(times)})')
                    if r.get('showCI'): band(ax, times, e_all, color)
                    if ct: ax.scatter(ct, cs, marker='+', color=color, s=36, linewidths=1.2, zorder=3)
                    ax.legend(frameon=False, fontsize=size - 1)
                ax.set_ylim(-0.02, 1.05)
                sns.despine(ax=ax)
                ax.set_title(wrap_label(r.get('title') or 'Kaplan-Meier Survival Curve', 44))
                ax.set_xlabel(wrap_label(r.get('xlabel') or x, 40))
                ax.set_ylabel(wrap_label(r.get('ylabel') or 'Survival probability', 36))
            elif typ == 'roc':
                a, removed = data_for([x, y], miss)
                scores = numeric(a[x])
                ys = a[y].astype(str)
                cats = list(dict.fromkeys(ys.tolist()))
                if len(cats) != 2: raise ValueError('ROC 圖的結局欄位必須剛好有 2 個類別。')
                ev = r.get('eventVal')
                if not ev or ev not in cats: ev = cats[1]
                y_bin = (ys == ev).astype(int).to_numpy()
                fpr, tpr, _, auc, _, _, _, _, _ = compute_roc(scores, y_bin)
                ax.plot(fpr, tpr, color=color, lw=2.2, label=f'AUC = {auc:.3f}')
                ax.plot([0, 1], [0, 1], color='#999999', ls='--', lw=1)
                ax.set_xlim(-0.02, 1.02)
                ax.set_ylim(-0.02, 1.02)
                ax.legend(loc='lower right', frameon=False, fontsize=size - 1)
                sns.despine(ax=ax)
                ax.set_title(wrap_label(r.get('title') or f'ROC Curve ({x})', 44))
                ax.set_xlabel(wrap_label(r.get('xlabel') or '1 − Specificity (False Positive Rate)', 40))
                ax.set_ylabel(wrap_label(r.get('ylabel') or 'Sensitivity (True Positive Rate)', 36))
            else:
                a, removed = data_for([x, y] if has_y else [x], miss)
                if typ in ('scatter', 'hist'): numeric(a[x])
                if has_y: numeric(a[y])
                catx = typ in ('box', 'violin', 'bar')
                cat_order = None
                if catx:
                    a[x] = a[x].astype(str)
                    if r.get('groups'):
                        a = a[a[x].isin(r['groups'])]
                        if a.empty: raise ValueError('選定組別沒有可繪製資料。')
                    if a[x].nunique() > 30: raise ValueError('類別圖的 X 軸最多 30 組。')
                    order_mode = r.get('order', 'data')
                    if order_mode == 'alpha':
                        cat_order = sorted(a[x].unique().tolist())
                    elif order_mode == 'median_desc' and has_y:
                        cat_order = a.groupby(x)[y].median().sort_values(ascending=False).index.tolist()
                    elif order_mode == 'median_asc' and has_y:
                        cat_order = a.groupby(x)[y].median().sort_values(ascending=True).index.tolist()
                    elif order_mode == 'count_desc':
                        cat_order = a[x].value_counts().index.tolist()
                    else:
                        cat_order = [g for g, _ in split_groups(a, x)]

                if typ == 'box':
                    sns.boxplot(data=a, x=x, y=y, order=cat_order, hue=x, hue_order=cat_order, palette=[r['colorMap'].get(str(v),color) for v in cat_order], legend=False, dodge=False, ax=ax, width=.5, showfliers=not show_points)
                    if show_points:
                        sns.stripplot(data=a, x=x, y=y, order=cat_order, color='#1c2028', alpha=r['opacity']/100, size=r['pointSize'], jitter=0.2, ax=ax)
                elif typ == 'violin':
                    sns.violinplot(data=a, x=x, y=y, order=cat_order, hue=x, hue_order=cat_order, palette=[r['colorMap'].get(str(v),color) for v in cat_order], legend=False, dodge=False, ax=ax, cut=0, inner='box')
                    if show_points:
                        sns.stripplot(data=a, x=x, y=y, order=cat_order, color='#1c2028', alpha=r['opacity']/100, size=r['pointSize'], jitter=0.18, ax=ax)
                elif typ == 'scatter':
                    sns.scatterplot(data=a, x=x, y=y, color=color, ax=ax, s=r['pointSize']**2, alpha=r['opacity']/100, edgecolor='white', linewidth=.4)
                    if show_points:
                        sns.regplot(data=a, x=x, y=y, scatter=False, color='#1c2028', line_kws={'lw': 1.4, 'ls': '--'}, ax=ax)
                elif typ == 'hist':
                    sns.histplot(data=a, x=x, color=color, ax=ax, bins='auto', edgecolor='white')
                elif typ == 'bar':
                    sns.countplot(data=a, x=x, order=cat_order, hue=x, hue_order=cat_order, palette=[r['colorMap'].get(str(v),color) for v in cat_order], legend=False, dodge=False, ax=ax)
                else:
                    raise ValueError('不支援的圖表類型。')

                sns.despine(ax=ax)
                ax.set_title(wrap_label(r.get('title') or '', 44))
                ax.set_xlabel(wrap_label(r.get('xlabel') or x, 40))
                ax.set_ylabel(wrap_label(r.get('ylabel') or (y if has_y else 'Count'), 36))

                for axname, iscat in [('x', catx), ('y', False)]:
                    if iscat: continue
                    lo = r.get(axname + 'min')
                    hi = r.get(axname + 'max')
                    step = r.get(axname + 'step')
                    if lo is not None or hi is not None:
                        lim = ax.get_xlim() if axname == 'x' else ax.get_ylim()
                        lo = lim[0] if lo is None else float(lo)
                        hi = lim[1] if hi is None else float(hi)
                        if not math.isfinite(lo) or not math.isfinite(hi) or lo >= hi:
                            raise ValueError('座標軸最小值必須小於最大值。')
                        (ax.set_xlim if axname == 'x' else ax.set_ylim)(lo, hi)
                    if step is not None:
                        step = float(step)
                        lim = ax.get_xlim() if axname == 'x' else ax.get_ylim()
                        if step <= 0 or not math.isfinite(step) or (lim[1] - lim[0]) / step > 100:
                            raise ValueError('刻度間距需大於零，且每軸不超過 100 個刻度。')
                        (ax.xaxis if axname == 'x' else ax.yaxis).set_major_locator(ticker.MultipleLocator(step))

                if catx and (a[x].nunique() > 5 or max((len(str(v)) for v in a[x].unique()), default=0) > 12):
                    ax.tick_params(axis='x', labelrotation=30)
                    for lbl in ax.get_xticklabels():
                        lbl.set_horizontalalignment('right')

            ax.title.set_fontsize(r['titleSize'])
            ax.xaxis.label.set_size(r['axisSize'])
            ax.yaxis.label.set_size(r['axisSize'])
            ax.tick_params(labelsize=r['tickSize'])
            if ax.get_legend():
                if not r['legend']: ax.get_legend().remove()
                else:
                    for item in ax.get_legend().get_texts(): item.set_fontsize(r['legendSize'])
            if typ=='km':
                lo = r.get('xmin') if r.get('xmin') is not None else 0
                hi = r.get('xmax') if r.get('xmax') is not None else max(1,float(max(times)))
                if lo<0 or hi<=lo: raise ValueError('請檢查時間軸範圍。')
                ax.set_xlim(lo,hi)
                if r.get('xstep') is not None:
                    if r['xstep']<=0 or (hi-lo)/r['xstep']>30: raise ValueError('請設定正間距，最多 30 個區間。')
                    ax.xaxis.set_major_locator(ticker.MultipleLocator(r['xstep']))
                else: ax.xaxis.set_major_locator(ticker.MaxNLocator(nbins=5))
                ax.set_ylim(r.get('ymin'),r.get('ymax'))
                if ax.get_ylim()[0]>=ax.get_ylim()[1]: raise ValueError('請檢查 Y 軸上下限。')
                if r.get('ystep') is not None:
                    if r['ystep']<=0 or np.ptp(ax.get_ylim())/r['ystep']>50: raise ValueError('請檢查 Y 軸間距。')
                    ax.yaxis.set_major_locator(ticker.MultipleLocator(r['ystep']))
            with warnings.catch_warnings(record=True) as ws:
                warnings.simplefilter('always')
                if typ == 'forest':
                    fig.subplots_adjust(left=.1,right=.87,top=.85,bottom=.2)
                else: fig.tight_layout()
                if typ=='km' and r['risk']:
                    if len(grp_list)>1:
                        r['colors']=[r['colorMap'].get(str(g),color) for g,_,_ in grp_list]
                    draw_risk(ax,grp_list,r)
                fig.canvas.draw()
                bounds=fig.get_tightbbox(fig.canvas.get_renderer())
                if bounds.width*bounds.height*dpi**2>34000000:
                    raise ValueError('輸出圖片過大，請縮小尺寸或降低 DPI。')
                png = io.BytesIO()
                svg = io.BytesIO()
                pdf = io.BytesIO()
                fig.savefig(png, format='png', dpi=dpi, facecolor='white', bbox_inches='tight')
                fig.savefig(svg, format='svg', facecolor='white', bbox_inches='tight')
                fig.savefig(pdf, format='pdf', facecolor='white', bbox_inches='tight')
                png.seek(0)
                tiff = io.BytesIO()
                Image.open(png).convert('RGB').save(tiff, format='TIFF', compression='tiff_lzw', dpi=(dpi, dpi))
                if any('Glyph' in str(w.message) for w in ws):
                    notes.append('目前字型可能缺少中文或特殊字元，請上傳支援該語言的 TTF / OTF 字型後重繪。')
            return {
                'png': base64.b64encode(png.getvalue()).decode(),
                'svg': base64.b64encode(svg.getvalue()).decode(),
                'pdf': base64.b64encode(pdf.getvalue()).decode(),
                'tiff': base64.b64encode(tiff.getvalue()).decode(),
                'n': len(a),
                'removed': removed,
                'notes': notes,
                'dpi': dpi,
                'width': width,
                'height': height,
                'seaborn': sns.__version__,
            }
        finally:
            plt.close(fig)

def export_results_xlsx():
    if LAST_RESULT is None: raise ValueError('請先執行統計分析。')
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine='openpyxl') as writer:
        meta = pd.DataFrame([
            ['分析方法', LAST_RESULT['title']],
            ['有效樣本 n', LAST_RESULT['n']],
            ['排除缺失列', LAST_RESULT['removed']],
            ['摘要', LAST_RESULT.get('summary', '')],
            *[[k, v] for k, v in LAST_RESULT['metrics']],
        ], columns=['項目', '數值'])
        meta.to_excel(writer, sheet_name='Summary', index=False)
        for i, t in enumerate(LAST_RESULT.get('tables', []), 1):
            sname = f"Table_{i}"
            pd.DataFrame(t['rows'], columns=t['headers']).to_excel(writer, sheet_name=sname, index=False)
    return {'xlsx': base64.b64encode(buf.getvalue()).decode()}

def export_data_csv():
    df = active_df()
    if df is None: raise ValueError('請先匯入資料。')
    csv_bytes = df.to_csv(index=False).encode('utf-8-sig')
    return {'csv': base64.b64encode(csv_bytes).decode()}

def dispatch(r):
    global DATASETS, ACTIVE_ID, LAST_RESULT
    op = r.get('op')
    if op == 'load':
        with open('/inputdata', 'rb') as f: return load_file(r['name'], f.read())
    if op == 'sheet': return switch_sheet(r['sheet'])
    if op == 'select_dataset': return select_dataset(r['id'])
    if op == 'remove_dataset': return remove_dataset(r['id'])
    if op == 'merge_datasets': return merge_datasets(r)
    if op == 'preview': return preview_page(r.get('page', 1), r.get('pageSize', 20))
    if op == 'clear':
        DATASETS.clear()
        ACTIVE_ID = None
        LAST_RESULT = None
        return {'cleared': True, 'datasets': []}
    if op == 'analyze': return analyze(r)
    if op == 'plot': return plot(r)
    if op == 'export_xlsx': return export_results_xlsx()
    if op == 'export_csv': return export_data_csv()
    raise ValueError('未知操作。')
