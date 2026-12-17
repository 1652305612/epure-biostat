"""Local-only statistical analysis. Request fields are data, never executable code."""
import io, json, math, base64, warnings, csv, textwrap
import numpy as np
import pandas as pd
from scipy import stats
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager, ticker
import seaborn as sns

DF = None
RAW = None
NAME = None
SHEETS = []
SHEET = None
MISSING = ['', 'NA', 'N/A', '#N/A', '#NA', 'NaN', 'NULL', 'null', 'na', 'nan', '#VALUE!', '#DIV/0!', '#REF!', '#NAME?', '#NUM!']
MISSING_LOWER = {m.lower() for m in MISSING}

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
    if not d.columns.is_unique: raise ValueError('欄名重複，請先修改原始資料。')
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

def describe_dataset():
    columns = []
    for c in DF.columns:
        s = DF[c]
        valid = int(s.notna().sum())
        numerical = valid > 0 and pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)
        count = int(s.nunique(dropna=True))
        cats = []
        counts = {}
        if 0 < count <= 100:
            non_null = s.dropna().astype(str)
            vc = non_null.value_counts(sort=False)
            cats = list(dict.fromkeys(non_null.tolist()))
            counts = {k: int(vc[k]) for k in cats}
        columns.append({
            'name': c,
            'numeric': bool(numerical),
            'valid': valid,
            'missing': int(s.isna().sum()),
            'unique': count,
            'categories': cats,
            'counts': counts,
        })
    return {
        'name': NAME,
        'sheet': SHEET,
        'sheets': SHEETS,
        'rows': len(DF),
        'columns': columns,
        'missing': int(DF.isna().sum().sum()),
        'preview': rows_of(DF.head(8).itertuples(index=False, name=None)),
    }

def load_file(name, raw, sheet=None):
    global DF, RAW, NAME, SHEETS, SHEET
    ext = name.lower().rsplit('.', 1)[-1]
    sheets = []
    selected = None
    if ext in ['csv', 'tsv']:
        for enc in ['utf-8-sig', 'utf-8', 'big5', 'cp950']:
            try:
                s = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValueError('無法辨識文字編碼，請改存 UTF-8 CSV。')
        sep = '\t' if ext == 'tsv' else ','
        if ext == 'csv':
            try:
                sep = csv.Sniffer().sniff(s[:4096], delimiters=',;\t').delimiter
            except csv.Error:
                pass
        d = pd.read_csv(io.StringIO(s), sep=sep, engine='python', keep_default_na=False, na_values=MISSING)
    elif ext in ['xlsx', 'xls']:
        with pd.ExcelFile(io.BytesIO(raw), engine='openpyxl' if ext == 'xlsx' else 'xlrd') as xf:
            sheets = xf.sheet_names
            selected = sheet or sheets[0]
            if selected not in sheets: raise ValueError('找不到工作表。')
            d = pd.read_excel(xf, sheet_name=selected, keep_default_na=False, na_values=MISSING)
    else:
        raise ValueError('不支援此檔案格式。')
    clean = normalize(d)
    DF, RAW, NAME, SHEETS, SHEET = clean, raw, name, sheets, selected
    return describe_dataset()

def data_for(cols, missing='drop'):
    if DF is None: raise ValueError('請先匯入資料。')
    if not all(c in DF.columns for c in cols): raise ValueError('請選擇有效欄位。')
    if len(set(cols)) != len(cols): raise ValueError('請選擇不同欄位。')
    a = DF[cols].copy()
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
    if p is None: return ''
    return 'p < .001' if p < 0.001 else f'p = {p:.3f}'

def result(title, n, removed, metrics, tables=None, notes=None, p=None, alpha=.05, excluded=0, summary=''):
    if p is not None and not math.isfinite(float(p)):
        raise ValueError('統計量或 p 值無法定義，請檢查樣本變異或資料分布。')
    return {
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

def table(title, headers, rows): return {'title': title, 'headers': headers, 'rows': rows_of(rows)}

def analyze(r):
    method = r['method']
    x = r['x']
    y = r.get('y')
    alpha = float(r.get('alpha', .05))
    a, removed = data_for([x] if method == 'descriptive' else [x, y], r.get('missing', 'drop'))

    if method == 'descriptive':
        s = a[x]
        vals = desc(s)
        summary = f"{x} (n = {vals[0]}): M = {vals[1]:.2f}, SD = {vals[2]:.2f}, Mdn = {vals[3]:.2f} (IQR {vals[4]:.2f}–{vals[5]:.2f})" if vals[2] is not None else f"{x} (n = {vals[0]}): M = {vals[1]:.2f}"
        return result('描述性統計', len(a), removed, list(zip(DESC_HEADERS, vals)), notes=['SD 使用樣本標準差（n−1）；四分位數使用線性插值。'], summary=summary)

    if method in ('welch', 'mannwhitney', 'anova', 'kruskal'):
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
            groups = list(a.groupby(y, sort=False)[x])

        if len(groups) < 2 or len(groups) > 30:
            raise ValueError('分析需要 2–30 個有效獨立組別。')
        small = [f'{g} (n={len(s)})' for g, s in groups if len(s) < 2]
        if small:
            raise ValueError(f'以下組別有效數據不足兩筆，請排除或合併後再分析：{"、".join(small[:8])}{"…" if len(small) > 8 else ""}。')

        arr = [numeric(s) for _, s in groups]
        tbl = [table('各組描述性統計', [y, *DESC_HEADERS], [[g, *desc(s)] for g, s in groups])]

        if method == 'welch':
            v1, v2 = [np.var(v, ddof=1) / len(v) for v in arr]
            if v1 + v2 == 0: raise ValueError('兩組皆無變異，無法進行 Welch t 檢定。')
            t, p = stats.ttest_ind(*arr, equal_var=False)
            df = (v1 + v2) ** 2 / (v1 * v1 / (len(arr[0]) - 1) + v2 * v2 / (len(arr[1]) - 1))
            diff = np.mean(arr[0]) - np.mean(arr[1])
            se = np.sqrt(v1 + v2)
            crit = stats.t.ppf(1 - alpha / 2, df)
            ci_lo, ci_hi = diff - crit * se, diff + crit * se
            summary = f"Welch's t({df:.2f}) = {t:.2f}, {fmt_p(p)}, ΔM = {diff:.2f}, {100*(1-alpha):g}% CI [{ci_lo:.2f}, {ci_hi:.2f}]"
            return result('Welch 獨立樣本 t 檢定（雙尾）', len(a), removed, [('t', t), ('df', df), ('p', p), ('平均差', diff)], tbl + [table(f'{100*(1-alpha):g}% 信賴區間', ['平均差下限', '平均差上限'], [[ci_lo, ci_hi]])], ['假設兩組獨立，樣本來自近似常態群體（或有足夠樣本）。未要求等變異。'], p, alpha, excluded, summary)

        if method == 'mannwhitney':
            u, p = stats.mannwhitneyu(arr[0], arr[1], alternative='two-sided')
            n1, n2 = len(arr[0]), len(arr[1])
            r_rb = 1 - (2 * u) / (n1 * n2)
            mdiff = np.median(arr[0]) - np.median(arr[1])
            summary = f"Mann-Whitney U = {u:.1f}, {fmt_p(p)}, r = {abs(r_rb):.2f} ({groups[0][0]} Mdn = {np.median(arr[0]):.2f} vs {groups[1][0]} Mdn = {np.median(arr[1]):.2f})"
            return result('Mann-Whitney U 檢定（雙尾無母數）', len(a), removed, [('U', u), ('p', p), ('中位數差', mdiff), ('Rank-biserial r', r_rb)], tbl, ['無母數檢定，不要求常態分布，適合偏態或含離群值的獨立兩組比較。'], p, alpha, excluded, summary)

        if method == 'kruskal':
            h, p = stats.kruskal(*arr)
            df = len(arr) - 1
            n_tot = sum(len(v) for v in arr)
            eps2 = max(0.0, (h - df) / (n_tot - len(arr))) if n_tot > len(arr) else 0.0
            summary = f"Kruskal-Wallis H({df}) = {h:.2f}, {fmt_p(p)}, ε² = {eps2:.2f}"
            return result('Kruskal-Wallis 檢定（無母數多組）', len(a), removed, [('H', h), ('df', df), ('p', p), ('ε²', eps2)], tbl, ['無母數多組比較，不要求常態分布或等變異。顯著時建議另作 Dunn 事後比較。'], p, alpha, excluded, summary)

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
        notes = ['假設觀察值獨立、各組殘差近似常態且變異數相等。顯著不代表每一組皆不同；如需定位差異，另作事後比較。']
        if np.isfinite(levene) and levene < alpha:
            notes.append('Levene 中位數檢定提示等變異假設可能不成立，建議改用 Kruskal-Wallis 檢定或 Welch ANOVA。')
        tbl.append(table('ANOVA 表', ['來源', 'SS', 'df', 'MS', 'F', 'p'], [['Between', ssb, dfb, ssb / dfb, f, p], ['Within', ssw, dfw, ssw / dfw, None, None], ['Total', ssb + ssw, dfb + dfw, None, None, None]]))
        summary = f"One-way ANOVA F({dfb}, {dfw}) = {f:.2f}, {fmt_p(p)}, η² = {eta2:.2f}"
        return result('One-way ANOVA', len(a), removed, [('F', f), ('df 1', dfb), ('df 2', dfw), ('p', p), ('η²', eta2), ('Levene p', levene)], tbl, notes, p, alpha, excluded, summary)

    if method == 'pearson':
        u, v = numeric(a[x]), numeric(a[y])
        n = len(a)
        if n < 3 or np.ptp(u) == 0 or np.ptp(v) == 0: raise ValueError('Pearson 相關需要至少三對資料，且兩欄皆須有變異。')
        rr = stats.pearsonr(u, v)
        ci = rr.confidence_interval(confidence_level=1 - alpha)
        summary = f"Pearson r({n-2}) = {rr.statistic:.2f}, {fmt_p(rr.pvalue)}, r² = {rr.statistic**2:.2f}, {100*(1-alpha):g}% CI [{ci.low:.2f}, {ci.high:.2f}]"
        return result('Pearson 相關分析（雙尾）', n, removed, [('r', rr.statistic), ('p', rr.pvalue), ('n', n), ('r²', rr.statistic ** 2)], [table(f'{100*(1-alpha):g}% 信賴區間', ['下限', '上限'], [[ci.low, ci.high]])], ['假設觀察對獨立，推論需合理的線性及分布條件；若含極端離群值，建議改用 Spearman 等級相關。'], rr.pvalue, alpha, summary=summary)

    if method == 'spearman':
        u, v = numeric(a[x]), numeric(a[y])
        n = len(a)
        if n < 3 or np.ptp(u) == 0 or np.ptp(v) == 0: raise ValueError('Spearman 相關需要至少三對資料，且兩欄皆須有變異。')
        rr = stats.spearmanr(u, v)
        summary = f"Spearman ρ(n = {n}) = {rr.statistic:.2f}, {fmt_p(rr.pvalue)}"
        return result('Spearman 等級相關分析（雙尾無母數）', n, removed, [('ρ', rr.statistic), ('p', rr.pvalue), ('n', n)], [], ['衡量單調關聯性，對偏態分布與極端離群值（例如高突變樣本）較具穩健性；相關不代表因果。'], rr.pvalue, alpha, summary=summary)

    if method == 'chi':
        if a[x].nunique() > 50 or a[y].nunique() > 50: raise ValueError('類別數過多（上限各 50）；請選擇類別欄位。')
        ct = pd.crosstab(a[x].astype(str), a[y].astype(str))
        if min(ct.shape) < 2: raise ValueError('卡方獨立性檢定需要至少 2×2 列聯表。')
        chi, p, df, expected = stats.chi2_contingency(ct, correction=False)
        n = int(ct.values.sum())
        cramer = np.sqrt(chi / (n * min(ct.shape[0] - 1, ct.shape[1] - 1)))
        under = int((expected < 5).sum())
        pct = under / expected.size * 100
        notes = ['使用 Pearson χ²（不做 Yates 連續性校正）；觀察值須獨立。']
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
    has_y = typ in ('box', 'scatter', 'violin')
    a, removed = data_for([x, y] if has_y else [x], r.get('missing', 'drop'))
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
            cat_order = list(dict.fromkeys(a[x].tolist()))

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
            if typ == 'box':
                sns.boxplot(data=a, x=x, y=y, order=cat_order, color=color, ax=ax, width=.5, showfliers=not show_points)
                if show_points:
                    sns.stripplot(data=a, x=x, y=y, order=cat_order, color='#1c2028', alpha=0.55, size=3.5, jitter=0.2, ax=ax)
            elif typ == 'violin':
                sns.violinplot(data=a, x=x, y=y, order=cat_order, color=color, ax=ax, cut=0, inner='box')
                if show_points:
                    sns.stripplot(data=a, x=x, y=y, order=cat_order, color='#1c2028', alpha=0.5, size=3.2, jitter=0.18, ax=ax)
            elif typ == 'scatter':
                sns.scatterplot(data=a, x=x, y=y, color=color, ax=ax, s=45, edgecolor='white', linewidth=.4)
            elif typ == 'hist':
                sns.histplot(data=a, x=x, color=color, ax=ax, bins='auto', edgecolor='white')
            elif typ == 'bar':
                sns.countplot(data=a, x=x, order=cat_order, color=color, ax=ax)
            else:
                raise ValueError('不支援的圖表類型。')

            sns.despine(ax=ax)
            raw_title = r.get('title') or ''
            raw_xlabel = r.get('xlabel') or x
            raw_ylabel = r.get('ylabel') or (y if has_y else 'Count')
            ax.set_title(wrap_label(raw_title, 44))
            ax.set_xlabel(wrap_label(raw_xlabel, 40))
            ax.set_ylabel(wrap_label(raw_ylabel, 36))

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

            with warnings.catch_warnings(record=True) as ws:
                warnings.simplefilter('always')
                fig.tight_layout()
                png = io.BytesIO()
                svg = io.BytesIO()
                fig.savefig(png, format='png', dpi=dpi, facecolor='white', bbox_inches='tight')
                fig.savefig(svg, format='svg', facecolor='white', bbox_inches='tight')
                if any('Glyph' in str(w.message) for w in ws):
                    notes.append('目前字型可能缺少中文或特殊字元，請上傳支援該語言的 TTF / OTF 字型後重繪。')
            return {
                'png': base64.b64encode(png.getvalue()).decode(),
                'svg': base64.b64encode(svg.getvalue()).decode(),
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

def dispatch(r):
    global DF, RAW, NAME, SHEETS, SHEET
    op = r.get('op')
    if op == 'load':
        with open('/inputdata', 'rb') as f: return load_file(r['name'], f.read())
    if op == 'sheet': return load_file(NAME, RAW, r['sheet'])
    if op == 'clear': DF = RAW = NAME = SHEET = None; SHEETS = []; return {'cleared': True}
    if op == 'analyze': return analyze(r)
    if op == 'plot': return plot(r)
    raise ValueError('未知操作。')
