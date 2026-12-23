"""Data preparation, additional statistics and the seaborn gallery.

Runs in the same namespace as engine.py (loaded right after it), so it reuses its helpers.
Request fields are data, never executable code.
"""
import itertools
import re

SENTINELS = [-9, -99, -999, -9999, -99999, 99, 999, 9999, 99999, 888, 8888, 777]


# ---------------------------------------------------------------- helpers
def need_df():
    df = active_df()
    if df is None: raise ValueError('請先匯入資料。')
    return df

def is_num(s):
    return pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)

def txt(s):
    """Text labels in which 1.0 (an integer column that once held gaps) reads the same as 1."""
    v = s.dropna()
    if is_num(s) and len(v) and np.all(v == np.round(v)): return s.map(lambda x: x if pd.isna(x) else str(int(x)))
    return s.map(lambda x: x if pd.isna(x) else str(x))

def pick(p, key, label):
    v = p.get(key)
    if not v: raise ValueError(f'請選擇「{label}」。')
    return v

def pick_many(p, key, label, least=1):
    v = list(dict.fromkeys(p.get(key) or []))
    if len(v) < least: raise ValueError(f'「{label}」至少需要選 {least} 個欄位。')
    return v

def numval(p, key, default=None):
    v = p.get(key)
    if v is None or v == '': return default
    v = float(v)
    if not math.isfinite(v): raise ValueError('數值設定無效。')
    return v

def numlist(text):
    out = []
    for part in re.split(r'[,，;、\s]+', str(text or '').strip()):
        if not part: continue
        try: out.append(float(part))
        except ValueError: raise ValueError(f'「{part}」不是有效數字。')
    return out

def adjust(pvals, how):
    p = np.asarray(pvals, dtype=float)
    m = len(p)
    if how == 'none' or m == 0: return p
    if how == 'bonferroni': return np.minimum(1, p * m)
    if how == 'fdr_bh':
        o = np.argsort(p)[::-1]
        q = np.minimum.accumulate(p[o] * m / np.arange(m, 0, -1))
        out = np.empty(m); out[o] = np.minimum(1, q)
        return out
    return holm_adjust(p)

ADJ_NAME = {'holm': 'Holm', 'bonferroni': 'Bonferroni', 'fdr_bh': 'FDR (BH)', 'none': '未校正'}

def pct_ci(k, n, alpha=.05):
    """Wilson score interval."""
    if n == 0: return None, None, None
    ci = stats.binomtest(int(k), int(n)).proportion_ci(1 - alpha, method='wilson')
    return k / n, float(ci.low), float(ci.high)

def design(a, xs):
    """Numeric columns stay continuous; other columns become dummies against their first level."""
    cols, names = [], []
    for c in xs:
        if is_num(a[c]):
            cols.append(a[c].to_numpy(dtype=float)); names.append(c)
        else:
            s = a[c].astype(str)
            lv = level_order(c, s)
            if len(lv) < 2 or len(lv) > 20: raise ValueError(f'「{c}」需要 2–20 個類別才能放入模型。')
            for v in lv[1:]:
                cols.append((s == v).to_numpy(dtype=float)); names.append(f'{c}: {v} vs {lv[0]}')
    X = np.column_stack(cols)
    if np.any(X.std(axis=0) == 0): raise ValueError('有自變項在有效資料中沒有變異，請移除。')
    Z = (X - X.mean(axis=0)) / X.std(axis=0)
    if np.linalg.matrix_rank(Z) < Z.shape[1]: raise ValueError('自變項之間完全共線，請移除重複資訊的欄位。')
    if len(a) <= X.shape[1] + 1: raise ValueError('有效樣本數不足以估計這麼多參數。')
    return X, names

def binary_y(a, y, ev):
    ys = a[y].astype(str)
    cats = level_order(y, ys)
    if len(cats) != 2: raise ValueError(f'「{y}」在有效資料中必須剛好有 2 個類別。')
    if ev not in cats: ev = cats[1]
    return (ys == ev).to_numpy(dtype=float), ev

def fig_png(fig):
    b = io.BytesIO()
    fig.savefig(b, format='png', dpi=200, facecolor='white', bbox_inches='tight')
    plt.close(fig)
    return base64.b64encode(b.getvalue()).decode()

def fig_axes(w=6, h=4.2, n=1):
    sns.set_theme(style='ticks', context='paper', rc={'font.family': 'DejaVu Sans', 'font.size': 11, 'figure.facecolor': 'white'})
    return plt.subplots(1, n, figsize=(w, h))

GOLD, NAVY = '#897451', '#3b5b7a'


# ---------------------------------------------------------------- data quality
def detect_sentinels(df, cols=None):
    found = {}
    for c in cols or df.columns:
        if not is_num(df[c]): continue
        v = df[c].dropna()
        codes = [k for k in SENTINELS if (v == k).any()]
        rest = v[~v.isin(codes)]
        if not codes or len(rest) < 5: continue
        q1, q3 = rest.quantile([.25, .75])
        span = max(q3 - q1, (rest.max() - rest.min()) * .1, 1e-9)
        hit = {k: int((v == k).sum()) for k in codes
               if k > rest.max() + 3 * span or k < rest.min() - 3 * span or (k < 0 and rest.min() >= 0)}
        if hit: found[c] = hit
    return found

def mostly_numeric(s):
    """Text column that is really numeric apart from a few entries such as '<0.1' or 'pending'."""
    if is_num(s) or s.notna().sum() < 10: return None
    v = pd.to_numeric(s, errors='coerce'); bad = v.isna() & s.notna()
    return (v, bad) if 0 < bad.sum() <= .2 * s.notna().sum() else None

def little_mcar(df):
    num = df[[c for c in df.columns if is_num(df[c]) and df[c].nunique() > 1]]
    num = num[num.isna().sum().sort_values(ascending=False, kind='stable').index[:25]].dropna(how='all')
    if not num.isna().any().any(): return None, '數值欄位沒有缺失，不需要 MCAR 檢定。'
    if num.shape[1] < 2 or len(num) < 10: return None, '數值欄位或樣本數不足，無法進行 MCAR 檢定。'
    X = num.to_numpy(dtype=float)
    X = (X - np.nanmean(X, axis=0)) / np.nanstd(X, axis=0)
    n, k = X.shape
    pats, inv = np.unique(np.isnan(X), axis=0, return_inverse=True)
    inv = np.asarray(inv).reshape(-1)
    mu = np.zeros(k)
    S = np.cov(np.where(np.isnan(X), 0, X), rowvar=False, bias=True) + 1e-8 * np.eye(k)
    for _ in range(300):
        t1, t2 = np.zeros(k), np.zeros((k, k))
        for g, m in enumerate(pats):
            Xi = X[inv == g]; o = ~m
            full = Xi.copy()
            if m.any():
                B = S[np.ix_(m, o)] @ np.linalg.pinv(S[np.ix_(o, o)])
                full[:, m] = mu[m] + (Xi[:, o] - mu[o]) @ B.T
                t2[np.ix_(m, m)] += len(Xi) * (S[np.ix_(m, m)] - B @ S[np.ix_(o, m)])
            t1 += full.sum(axis=0); t2 += full.T @ full
        mu2 = t1 / n
        S2 = t2 / n - np.outer(mu2, mu2)
        done = max(np.abs(mu2 - mu).max(), np.abs(S2 - S).max()) < 1e-6
        mu, S = mu2, S2
        if done: break
    d2, dof = 0., -k
    for g, m in enumerate(pats):
        o = ~m
        Xi = X[inv == g][:, o]
        diff = Xi.mean(axis=0) - mu[o]
        d2 += len(Xi) * float(diff @ np.linalg.pinv(S[np.ix_(o, o)]) @ diff)
        dof += int(o.sum())
    if dof <= 0: return None, '缺失型態太少，自由度不足。'
    return (d2, dof, float(stats.chi2.sf(d2, dof))), ''

def missing_links(df):
    """Is missingness in a column related to other observed columns?"""
    rows = []
    miss = [c for c in df.columns if 2 < df[c].isna().sum() < len(df) - 2]
    for c in sorted(miss, key=lambda c: -df[c].isna().sum())[:10]:
        gap, hits = df[c].isna(), []
        for o in df.columns:
            s = df[o]
            if o == c or s.nunique() < 2 or (not is_num(s) and s.nunique() > 10): continue
            a, b = s[gap].dropna(), s[~gap].dropna()
            if len(a) < 3 or len(b) < 3: continue
            try:
                if is_num(s) and s.nunique() > 2: pv = stats.mannwhitneyu(a, b).pvalue
                else:
                    ct = pd.crosstab(gap[s.notna()], s.dropna())
                    pv = stats.chi2_contingency(ct)[1]
            except ValueError: continue
            hits.append((float(pv), o))
        if hits:
            q = adjust([h[0] for h in hits], 'fdr_bh')
            i = int(np.argmin(q))
            rows.append([c, int(gap.sum()), hits[i][1], hits[i][0], float(q[i]),
                         '可能為 MAR（缺失與該欄有關）' if q[i] < .05 else '未見明顯關聯'])
    return rows

def quality():
    df = need_df()
    n, k = df.shape
    nm = int(df.isna().sum().sum())
    dup = int(df.duplicated().sum())
    sent = detect_sentinels(df)
    rows = []
    for c in df.columns:
        s = df[c]; m = int(s.isna().sum()); out = None
        if is_num(s) and s.notna().sum() >= 8 and s.nunique() > 5:
            q1, q3 = s.quantile([.25, .75]); w = 3 * (q3 - q1)
            out = int(((s < q1 - w) | (s > q3 + w)).sum()) if w > 0 else 0
        rows.append([c, '全缺失' if m == n else '數值' if is_num(s) else '類別／文字', n - m, m, round(100 * m / n, 1),
                     int(s.nunique()), out, '、'.join(f'{a}（{b}）' for a, b in sent.get(c, {}).items()) or None])
    rows.sort(key=lambda r: -r[3])
    mc, why = little_mcar(df)
    notes = []
    if mc: notes.append(f"Little's MCAR：χ²({mc[1]}) = {mc[0]:.2f}，{fmt_p(mc[2])}。" + ('拒絕「完全隨機缺失」，直接刪除或簡單插補可能造成偏誤。' if mc[2] < .05 else '未拒絕「完全隨機缺失」。') + '最多納入缺失最多的 25 個數值欄位；變數多而樣本少時請保守解讀。')
    else: notes.append(why)
    if dup: notes.append(f'有 {dup} 列與其他列完全相同，請確認是否重複登錄。')
    if sent: notes.append('偵測到疑似缺失代碼（例如 -999），可在清理時轉為缺失。')
    mixed = [(c, mostly_numeric(df[c])) for c in df.columns]
    mixed = [(c, m) for c, m in mixed if m]
    if mixed: notes.append('數值欄夾雜文字：' + '；'.join(f'{c}（{"、".join(dict.fromkeys(df[c][m[1]].astype(str)[:3]))}，共 {int(m[1].sum())} 筆）' for c, m in mixed) + '。清理時會轉為缺失，該欄才能當數值使用。')
    tables = [table('各欄位完整性（依缺失數排序）', ['欄位', '型態', '有效數', '缺失數', '缺失率 %', '不同值', '極端值 (3×IQR)', '疑似缺失代碼'], rows)]
    links = missing_links(df)
    if links: tables.append(table('缺失與其他欄位的關聯（FDR 校正）', ['缺失欄位', '缺失數', '最相關欄位', 'p', '校正 p', '提示'], links))
    return result('資料健檢報告', n, 0, [('列數', n), ('欄數', k), ('完整率 %', round(100 * (1 - nm / (n * k)), 1)), ('缺失格數', nm), ('重複列', dup), ('完整無缺的列', int((~df.isna().any(axis=1)).sum()))],
                  tables, notes, summary=f'n = {n}, {k} variables, completeness {100 * (1 - nm / (n * k)):.1f}%')


# ---------------------------------------------------------------- cleaning
def add_dataset(name, df, levels):
    global ACTIVE_ID, NEXT_DS_ID
    ds_id = f'ds_{NEXT_DS_ID}'; NEXT_DS_ID += 1
    DATASETS[ds_id] = {'name': name, 'raw': None, 'sheets': [], 'sheet': None, 'df': df, 'levels': dict(levels)}
    ACTIVE_ID = ds_id

def iterative_impute(X, rounds=15):
    """Chained ridge regressions: each incomplete column predicted from all others, repeated."""
    M = np.isnan(X)
    mu, sd = np.nanmean(X, axis=0), np.nanstd(X, axis=0)
    sd[sd == 0] = 1
    Z = np.where(M, 0, (X - mu) / sd)
    order = [j for j in np.argsort(M.sum(axis=0)) if M[:, j].any()]
    for _ in range(rounds):
        old = Z.copy()
        for j in order:
            o = ~M[:, j]
            A = np.delete(Z, j, axis=1)
            am, ym = A[o].mean(axis=0), Z[o, j].mean()
            Ac = A[o] - am
            b = np.linalg.solve(Ac.T @ Ac + np.eye(A.shape[1]), Ac.T @ (Z[o, j] - ym))
            Z[~o, j] = ym + (A[~o] - am) @ b
        if np.abs(Z - old).max() < 1e-4: break
    return Z * sd + mu

def clean(r):
    src = active_ds()
    if src is None: raise ValueError('請先匯入資料。')
    raw = src['df']; df = raw.copy(); n0 = len(df)
    steps, cols, notes = [], [], []
    mode = r.get('mode', 'custom')
    chosen = [c for c in r.get('cols') or [] if c in df.columns]
    if r.get('sentinel', True):
        fixed = []
        for c in chosen if mode == 'custom' else df.columns:
            m = mostly_numeric(df[c])
            if m: df[c] = m[0]; fixed.append((c, int(m[1].sum())))
        if fixed: steps.append(['數值欄中的文字轉為缺失', '、'.join(c for c, _ in fixed), sum(k for _, k in fixed), None])
        hits = detect_sentinels(df, chosen if mode == 'custom' else None)
        for c, codes in hits.items(): df.loc[df[c].isin(list(codes)), c] = np.nan
        if hits: steps.append(['缺失代碼轉為缺失', '、'.join(hits), sum(sum(v.values()) for v in hits.values()), None])
    if mode == 'custom':
        if not chosen: raise ValueError('請先勾選要去除缺失值的欄位。')
        for c in chosen:
            m = int(df[c].isna().sum())
            cols.append([c, m, round(100 * m / n0, 1), '有缺失的列已刪除' if m else '沒有缺失'])
        bad = df[chosen].isna().any(axis=1)
        df = df[~bad].reset_index(drop=True)
        steps.append(['刪除勾選欄位有缺失的列', '、'.join(chosen), int(bad.sum()), len(df)])
        rest = int(df.isna().sum().sum())
        if rest: notes.append(f'未勾選的欄位仍保留 {rest} 個缺失格，分析用到這些欄位時才會排除該列。')
    else:
        skip = set(r.get('skip') or [])
        dup = df.duplicated(); df = df[~dup].reset_index(drop=True)
        steps.append(['移除完全重複的列', '', int(dup.sum()), len(df)])
        rate = df.isna().mean()
        drop = [c for c in df.columns if rate[c] > .5 and c not in chosen and c not in skip]
        for c in drop: cols.append([c, int(df[c].isna().sum()), round(100 * rate[c], 1), '缺失率 > 50%，刪除欄位'])
        df = df.drop(columns=drop); steps.append(['刪除缺失率 > 50% 的欄位', '、'.join(drop), len(drop), len(df)])
        basis = [c for c in df.columns if c not in skip]
        bad = df[basis].isna().mean(axis=1) > .5; df = df[~bad].reset_index(drop=True)
        steps.append(['刪除缺失率 > 50% 的列', '', int(bad.sum()), len(df)])
        if chosen:
            bad = df[chosen].isna().any(axis=1)
            for c in chosen: cols.append([c, int(df[c].isna().sum()), round(100 * df[c].isna().mean(), 1), '結果變數：不插補，缺失列刪除'])
            df = df[~bad].reset_index(drop=True); steps.append(['刪除結果變數缺失的列', '、'.join(chosen), int(bad.sum()), len(df)])
        if df.empty: raise ValueError('清理後沒有剩餘資料，請改用自訂模式。')
        filled = 0; chain = []
        nums = [c for c in df.columns if is_num(df[c]) and df[c].notna().any() and c not in skip]
        for c in [c for c in df.columns if df[c].isna().any() and c not in skip and c not in chosen]:
            m = int(df[c].isna().sum()); pc = 100 * m / len(df)
            if m == len(df): how = '全缺失，不處理'
            elif is_num(df[c]) and df[c].nunique() <= 2:
                v = df[c].mode().iloc[0]; df[c] = df[c].fillna(v); how = f'眾數插補（{v:g}）'; filled += m
            elif is_num(df[c]):
                if pc <= 5 or len(nums) < 2:
                    v = df[c].median(); df[c] = df[c].fillna(v); how = f'中位數插補（{v:.4g}）'; filled += m
                else: chain.append(c); how = 'MICE 式鏈式迴歸單次插補'; filled += m
            elif df[c].nunique() > 20: how = '文字／識別碼，不處理'
            elif pc <= 10:
                v = df[c].mode().iloc[0]; df[c] = df[c].fillna(v); how = f'眾數插補（{v}）'; filled += m
            else: df[c] = df[c].fillna('Unknown'); how = '新增類別 Unknown'; filled += m
            cols.append([c, m, round(pc, 1), how])
        if chain:
            Xi = pd.DataFrame(iterative_impute(df[nums].to_numpy(dtype=float)), columns=nums, index=df.index)
            for c in chain:
                v = Xi[c].clip(df[c].min(), df[c].max())
                known = df[c].dropna()
                if np.allclose(known, known.round()): v = v.round()
                df[c] = df[c].where(df[c].notna(), v)
        steps.append(['插補缺失格', '', filled, len(df)])
        notes.append('插補為單次插補，未反映插補的不確定性，p 值可能偏小；正式研究建議以完整案例分析對照。')
    if df.empty: raise ValueError('清理後沒有剩餘資料，請減少勾選的欄位。')
    if len(df) < .7 * n0: notes.append(f'樣本流失較多（{n0} → {len(df)}），請確認勾選的欄位是否合適。')
    for c in df.columns:
        if pd.api.types.is_float_dtype(df[c]) and df[c].notna().all() and (df[c] == df[c].round()).all() and df[c].abs().max() < 1e15: df[c] = df[c].astype('int64')
    add_dataset(re.sub(r'\.(csv|tsv|txt|xlsx?|json)$', '', src['name'], flags=re.I) + '（已清理）', df, {k: v for k, v in src.get('levels', {}).items() if k in df.columns})
    res = result('缺失值清理結果', len(df), n0 - len(df), [('清理前樣本數', n0), ('刪除列數', n0 - len(df)), ('清理後樣本數 n', len(df)), ('清理後缺失格', int(df.isna().sum().sum()))],
                 [table('清理步驟', ['步驟', '欄位', '數量', '剩餘列數'], steps), table('各欄位處理方式', ['欄位', '原缺失數', '缺失率 %', '處理方式'], cols)], notes,
                 summary=f'Cleaning ({", ".join(chosen) if mode == "custom" else "automatic"}): {n0} → {len(df)} rows ({n0 - len(df)} removed)')
    return {'data': describe_dataset(), 'result': res}


# ---------------------------------------------------------------- cut points
def scan_cut(x, score, minprop, perms, kind, rng):
    o = np.argsort(x, kind='mergesort'); xs, a = x[o], score[o]; n = len(x)
    idx = np.where(np.diff(xs) > 0)[0]; n1 = idx + 1
    keep = (n1 >= math.ceil(minprop * n)) & (n1 <= math.floor((1 - minprop) * n)); idx, n1 = idx[keep], n1[keep]
    if len(idx) == 0: raise ValueError('在每組最少比例的限制下沒有可用切點，請降低比例。')
    if kind == 'surv':
        sd = np.sqrt(n1 * (n - n1) / (n * (n - 1)) * np.sum((a - a.mean()) ** 2))
        def stat(c): return (c[..., idx] - n1 * a.mean()) / sd
    else:
        pos = a.sum(); neg = n - pos
        def stat(c): return (pos - c[..., idx]) / pos + (n1 - c[..., idx]) / neg - 1
    z = stat(np.cumsum(a)); j = int(np.argmax(np.abs(z)))
    top = []
    for s in range(0, perms, 250):
        b = min(250, perms - s)
        top.append(np.abs(stat(np.cumsum(rng.permuted(np.tile(a, (b, 1)), axis=1), axis=1))).max(axis=1))
    p = (1 + int((np.concatenate(top) >= abs(z[j]) - 1e-12).sum())) / (perms + 1) if perms else None
    return xs[idx], z, float(xs[idx[j]]), float(z[j]), p

def show_cut(v): return f'{v:.10g}'

def cut_labels(cuts, style, x):
    c = [show_cut(v) for v in cuts]
    if len(cuts) == 1:
        lo, hi = f'≤ {c[0]}', f'> {c[0]}'
        if style == 'plain': return ['Low', 'High']
        if style == 'zh': return [f'低 ({lo})', f'高 ({hi})']
        if style == 'range': return [lo, hi]
        return [f'Low ({lo})', f'High ({hi})']
    rng = [f'≤ {c[0]}'] + [f'{a}–{b}' for a, b in zip(c, c[1:])] + [f'> {c[-1]}']
    return rng if style == 'range' else [f'Q{i + 1}' if style == 'plain' else f'Q{i + 1} ({t})' for i, t in enumerate(rng)]

def cutpoint(r):
    ds = active_ds()
    if ds is None: raise ValueError('請先匯入資料。')
    df = ds['df']; p = r.get('p') or {}
    xs = pick_many(p, 'x', '要分組的數值欄位'); how = p.get('method', 'median'); style = p.get('labels', 'en')
    made, tables, notes, new, fig = [], [], [], {}, None
    for x in xs:
        v = pd.Series(numeric(df[x]), index=df.index); ok = v.dropna(); extra = ''
        if ok.nunique() < 2 or len(ok) < 4: raise ValueError(f'「{x}」有效數值不足或沒有變異，無法分組。')
        if how == 'median': cuts = [float(ok.median())]
        elif how == 'mean': cuts = [float(ok.mean())]
        elif how in ('tertile', 'quartile'): cuts = sorted({float(q) for q in np.quantile(ok, [1 / 3, 2 / 3] if how == 'tertile' else [.25, .5, .75])})
        elif how == 'custom':
            cuts = sorted(set(numlist(p.get('cuts'))))
            if not 1 <= len(cuts) <= 8: raise ValueError('請輸入 1–8 個自訂切點，例如 3, 10。')
        else:
            mp = numval(p, 'minprop', .1); perms = int(numval(p, 'perm', 1000)); rng = np.random.default_rng(20261223)
            if not .01 <= mp <= .45: raise ValueError('每組最少比例需介於 0.01–0.45。')
            if how == 'opt_surv':
                t, e = pick(p, 'time', '存活時間'), pick(p, 'event', '事件狀態')
                a, _ = data_for([x, t, e]); T = numeric(a[t]); E = (a[e].astype(str) == p.get('eventVal')).to_numpy(dtype=float)
                if np.any(T < 0): raise ValueError('存活時間不可為負值。')
                if E.sum() < 5: raise ValueError('事件數少於 5，無法可靠地尋找切點。')
                u, inv = np.unique(T, return_inverse=True); cnt = np.bincount(inv)
                score = E - np.cumsum(np.bincount(inv, weights=E) / cnt[::-1].cumsum()[::-1])[inv]
                cx, z, best, zb, pa = scan_cut(numeric(a[x]), score, mp, perms, 'surv', rng)
                b = abs(zb); phi = stats.norm.pdf(b)
                pl = min(1., max(0., 4 * phi / b + phi * (b - 1 / b) * math.log(((1 - mp) / mp) ** 2)))
                tables.append(table(f'{x}：最大選擇 log-rank', ['切點', '|Z|', '未校正 p', 'Lausen–Schumacher 校正 p', '排列檢定校正 p'], [[best, b, 2 * stats.norm.sf(b), pl, pa]]))
                ylab = 'Standardized log-rank statistic'
            else:
                y = pick(p, 'outcome', '二元結果'); a, _ = data_for([x, y]); yb, ev = binary_y(a, y, p.get('outcomeVal'))
                cx, z, best, zb, pa = scan_cut(numeric(a[x]), yb, mp, perms, 'bin', rng)
                tables.append(table(f'{x}：ROC Youden（陽性 = {ev}）', ['切點', 'Youden J', '方向', '排列檢定校正 p'], [[best, abs(zb), '高值傾向陽性' if zb > 0 else '低值傾向陽性', pa]]))
                ylab = 'Youden index'
            cuts = [best]
            if fig is None:
                f, ax = fig_axes(); ax.plot(cx, np.abs(z), color=GOLD, lw=1.6); ax.axvline(best, color=NAVY, ls='--', lw=1)
                ax.set_xlabel(x if len(x) < 40 else 'Cut point'); ax.set_ylabel(ylab); sns.despine(ax=ax); fig = fig_png(f)
            extra = '最佳切點是從同一份資料挑出來的，後續檢定的 p 值會偏小，請報告校正後 p。'
        inside = [c for c in cuts if ok.min() <= c < ok.max()]
        if not inside: raise ValueError(f'「{x}」的切點不在資料範圍內。')
        if len(inside) < len(cuts): notes.append(f'{x}：超出資料範圍的切點已略過。')
        labels = cut_labels(inside, style, x)
        code = np.searchsorted(inside, v.to_numpy(dtype=float), side='left')
        g = pd.Series([labels[i] if m else np.nan for i, m in zip(code, v.notna())], index=df.index, dtype=object)
        name = str(p.get('name') or '').strip() if len(xs) == 1 else ''
        name = name or f'{x}_{ {"median": "median", "mean": "mean", "tertile": "tertile", "quartile": "quartile", "custom": "cut", "opt_surv": "optsurv", "opt_binary": "optroc"}[how]}'
        if name in df.columns and name not in ds.get('levels', {}): raise ValueError(f'欄位「{name}」已存在，請換一個新名稱。')
        new[name] = (g, labels); made.append(name)
        tables.insert(0, table(f'{name}（切點 {"、".join(show_cut(c) for c in inside)}）', ['組別', 'n', '最小值', '中位數', '最大值'],
                               [[l, int((g == l).sum()), v[g == l].min(), v[g == l].median(), v[g == l].max()] for l in labels]))
        if v.isna().any(): notes.append(f'{x} 有 {int(v.isna().sum())} 筆缺失，未分到任何組。')
        if extra and extra not in notes: notes.append(extra)
    for k, (g, labels) in new.items():
        df[k] = g; ds.setdefault('levels', {})[k] = labels
    first = new[made[0]]
    notes.insert(0, '等於切點的個案歸在較低組；第一個組別（低組）預設為 Cox 參考組。')
    res = result('變數分組結果', int(first[0].notna().sum()), int(first[0].isna().sum()),
                 [(l, int((first[0] == l).sum())) for l in first[1]], tables, notes, summary=f'New grouping variable: {", ".join(made)}')
    if fig: res['figure'] = fig
    return {'data': describe_dataset(), 'result': res, 'made': made}


# ---------------------------------------------------------------- additional statistics
EXT = {}
def ext(name):
    def deco(f): EXT[name] = f; return f
    return deco

@ext('describe_multi')
def _(p, alpha, miss):
    xs, g = pick_many(p, 'x', '變數'), p.get('group'); df = need_df(); num, cat = [], []
    parts = [('全體', df)] if not g else [(k, s) for k, s in split_groups(df[df[g].notna()], g)]
    for x in xs:
        for k, s in parts:
            v = s[x].dropna()
            if is_num(df[x]):
                if len(v) == 0: continue
                a = v.to_numpy(dtype=float); n = len(a); sd = np.std(a, ddof=1) if n > 1 else None
                se = sd / math.sqrt(n) if n > 1 else None; h = stats.t.ppf(1 - alpha / 2, n - 1) * se if n > 1 else None
                vary = n > 3 and sd > 0
                num.append([x, k, n, int(s[x].isna().sum()), a.mean(), sd, se, a.mean() - h if n > 1 else None, a.mean() + h if n > 1 else None, np.median(a), np.quantile(a, .75) - np.quantile(a, .25), a.min(), a.max(),
                            stats.skew(a, bias=False) if vary else None, stats.kurtosis(a, bias=False) if vary else None])
            else:
                v = v.astype(str)
                if v.nunique() > 50: raise ValueError(f'「{x}」類別超過 50 種，看起來是識別碼。')
                for lv in level_order(x, v): cat.append([x, k, lv, int((v == lv).sum()), round(100 * (v == lv).mean(), 1)])
    t = []
    if num: t.append(table('數值變數', ['變數', '組別', 'n', '缺失', '平均值', 'SD', 'SE', 'CI 下限', 'CI 上限', '中位數', 'IQR', '最小值', '最大值', '偏態', '峰態'], num))
    if cat: t.append(table('類別變數', ['變數', '組別', '類別', 'n', '%'], cat))
    return result('多變數描述統計', len(df), 0, [('變數數', len(xs)), ('組數', len(parts))], t, ['每個變數各自排除缺失值；峰態為超額峰態（常態 = 0）。'])

@ext('table1')
def _(p, alpha, miss):
    g, xs = pick(p, 'group', '分組欄位'), pick_many(p, 'x', '變數'); df = need_df(); df = df[df[g].notna()]; rule = p.get('rule', 'auto')
    gs = split_groups(df, g); rows = []
    if not 2 <= len(gs) <= 10: raise ValueError('分組欄位需要 2–10 組。')
    for x in [x for x in xs if x != g]:
        if is_num(df[x]) and df[x].nunique() > 2:
            arr = [s[x].dropna().to_numpy(dtype=float) for _, s in gs]
            if min(map(len, arr)) < 2 or np.ptp(np.concatenate(arr)) == 0: rows.append([x, *['—'] * len(gs), None, '資料不足']); continue
            normal = rule == 'normal' or (rule == 'auto' and all(3 <= len(a) and np.ptp(a) > 0 and (stats.shapiro(a) if len(a) <= 5000 else stats.normaltest(a)).pvalue >= .05 for a in arr))
            if normal: cells = [f'{a.mean():.2f} ± {a.std(ddof=1):.2f}' for a in arr]; pv = stats.ttest_ind(*arr, equal_var=False).pvalue if len(arr) == 2 else stats.f_oneway(*arr).pvalue; t = 'Welch t' if len(arr) == 2 else 'ANOVA'
            else: cells = [f'{np.median(a):.2f} [{np.quantile(a, .25):.2f}, {np.quantile(a, .75):.2f}]' for a in arr]; pv = stats.mannwhitneyu(*arr).pvalue if len(arr) == 2 else stats.kruskal(*arr).pvalue; t = 'Mann-Whitney' if len(arr) == 2 else 'Kruskal-Wallis'
            rows.append([x + ('，mean ± SD' if normal else '，median [IQR]'), *cells, float(pv), t])
        else:
            s = txt(df[x].dropna())
            if not 2 <= s.nunique() <= 20: rows.append([x, *['—'] * len(gs), None, '類別數不適合']); continue
            ct = pd.crosstab(s, df.loc[s.index, g].astype(str)).reindex(index=level_order(x, s), columns=[k for k, _ in gs], fill_value=0)
            if (ct.sum() == 0).any(): pv, t = None, '有組別無資料'
            else:
                _, pv, _, ex = stats.chi2_contingency(ct, correction=False); t = 'χ²'
                if ct.shape == (2, 2) and ex.min() < 5: pv = stats.fisher_exact(ct)[1]; t = 'Fisher'
                elif (ex < 5).mean() > .2: t = 'χ²（期望次數偏低）'
            rows.append([x + '，n (%)', *[''] * len(gs), pv, t])
            for lv in ct.index: rows.append(['　' + lv, *[f'{ct.loc[lv, k]} ({100 * ct.loc[lv, k] / max(1, ct[k].sum()):.1f}%)' for k, _ in gs], None, ''])
    return result('Table 1 基本特性表', len(df), 0, [(f'{k}', len(s)) for k, s in gs], [table('Table 1', ['特性', *[f'{k} (n={len(s)})' for k, s in gs], 'p', '檢定'], rows)], ['每列各自排除缺失值；p 值未做多重比較校正。'])

@ext('normality_multi')
def _(p, alpha, miss):
    xs, g = pick_many(p, 'x', '數值欄位'), p.get('group'); df = need_df(); rows = []
    for x in xs:
        for k, s in ([('全體', df)] if not g else split_groups(df[df[g].notna()], g)):
            a = numeric(s[x].dropna())
            if len(a) < 3 or np.ptp(a) == 0: rows.append([x, k, len(a), None, None, None, None, '資料不足']); continue
            w, pv = stats.shapiro(a) if len(a) <= 5000 else (None, stats.normaltest(a).pvalue)
            rows.append([x, k, len(a), w, pv, stats.skew(a), stats.kurtosis(a), '偏離常態' if pv < alpha else '未見偏離'])
    x = xs[0]; a = numeric(df[x].dropna()); f, ax = fig_axes(9, 4, 2)
    sns.histplot(x=a, ax=ax[0], color=GOLD, edgecolor='white'); ax[0].set_xlabel('Value')
    (o, y), (sl, ic, _) = stats.probplot(a); ax[1].plot(o, y, 'o', ms=3.5, color=NAVY); ax[1].plot(o, sl * o + ic, color=GOLD, lw=1.3)
    ax[1].set_xlabel('Theoretical quantiles'); ax[1].set_ylabel('Sample quantiles'); f.suptitle(f'{x}: histogram and Q–Q plot'); sns.despine(fig=f); f.tight_layout()
    r = result('多變數／分組常態性檢定', len(df), 0, [('檢定數', len(rows))], [table('Shapiro-Wilk', ['變數', '組別', 'n', 'W', 'p', '偏態', '峰態', '判讀'], rows)], ['n > 5,000 時改用 D’Agostino-Pearson 檢定。圖為第一個變數的整體分布。'])
    r['figure'] = fig_png(f); return r

@ext('ttest_one')
def _(p, alpha, miss):
    x = pick(p, 'x', '數值欄位'); mu = numval(p, 'mu', 0.); alt = p.get('alt', 'two-sided'); a, rm = data_for([x], miss); v = numeric(a[x])
    if len(v) < 2 or np.ptp(v) == 0: raise ValueError('需要至少兩筆有變異的資料。')
    t = stats.ttest_1samp(v, mu, alternative=alt); ci = stats.ttest_1samp(v, mu).confidence_interval(1 - alpha); d = (v.mean() - mu) / v.std(ddof=1)
    return result('單一樣本 t 檢定' + ALT_NAME[alt], len(v), rm, [('t', t.statistic), ('df', len(v) - 1), ('p', t.pvalue), ('平均值', v.mean()), ("Cohen's d", d)],
                  [table(f'平均值 {100 * (1 - alpha):g}% 信賴區間（雙尾）', ['下限', '上限', '檢定值 μ₀'], [[ci.low, ci.high, mu]])], ['假設資料近似常態或樣本數足夠。'], t.pvalue, alpha,
                  summary=f'One-sample t({len(v) - 1}) = {t.statistic:.2f}, {fmt_p(t.pvalue)}, M = {v.mean():.2f}, d = {d:.2f}')

@ext('ttest_ind')
def _(p, alpha, miss):
    x, g = pick(p, 'x', '數值欄位'), pick(p, 'group', '分組欄位'); alt = p.get('alt', 'two-sided'); a, rm = data_for([x, g], miss); numeric(a[x]); gs = split_groups(a, g)
    if len(gs) != 2: raise ValueError('分組欄位在有效資料中必須剛好 2 組；多組資料請用 Welch 檢定選兩組。')
    (n1, s1), (n2, s2) = gs; u, v = numeric(s1[x]), numeric(s2[x])
    if min(len(u), len(v)) < 2 or np.ptp(u) + np.ptp(v) == 0: raise ValueError('兩組各需至少兩筆且有變異的資料。')
    lev = stats.levene(u, v, center='median').pvalue; rows = []
    for lab, eq in (('Student（等變異）', True), ('Welch（不等變異）', False)):
        t = stats.ttest_ind(u, v, equal_var=eq, alternative=alt); ci = stats.ttest_ind(u, v, equal_var=eq).confidence_interval(1 - alpha); rows.append([lab, t.statistic, t.df, t.pvalue, ci.low, ci.high])
    sp = math.sqrt(((len(u) - 1) * u.var(ddof=1) + (len(v) - 1) * v.var(ddof=1)) / (len(u) + len(v) - 2)); d = (u.mean() - v.mean()) / sp
    use = rows[1] if lev < .05 else rows[0]
    return result('獨立樣本 t 檢定' + ALT_NAME[alt], len(a), rm, [('t', use[1]), ('df', use[2]), ('p', use[3]), ('平均差', u.mean() - v.mean()), ("Cohen's d", d), ('Levene p', lev)],
                  [table('各組描述統計', [g, *DESC_HEADERS], [[n1, *desc(s1[x])], [n2, *desc(s2[x])]]), table('兩種 t 檢定', ['方法', 't', 'df', 'p', '平均差 CI 下限', '平均差 CI 上限'], rows)],
                  [f'上方指標採用 {use[0]}：Levene p {"<" if lev < .05 else "≥"} 0.05。平均差 = {n1} − {n2}。'], use[3], alpha, summary=f't({use[2]:.1f}) = {use[1]:.2f}, {fmt_p(use[3])}, d = {d:.2f}')

def rename(a, cols):
    b = a[list(cols)].copy(); b.columns = [f'v{i}' for i in range(len(cols))]; return b

@ext('anova2')
def _(p, alpha, miss):
    import statsmodels.formula.api as smf, statsmodels.api as sm
    y, f1, f2 = pick(p, 'y', '依變項'), pick(p, 'a', '因子 A'), pick(p, 'b', '因子 B'); a, rm = data_for([y, f1, f2], miss); numeric(a[y]); d = rename(a, [y, f1, f2])
    d.v1, d.v2 = d.v1.astype(str), d.v2.astype(str); cells = d.groupby(['v1', 'v2']).v0.agg(['size', 'mean', 'std']).reset_index(); inter = p.get('inter', 'yes') == 'yes'
    if min(d.v1.nunique(), d.v2.nunique()) < 2 or max(d.v1.nunique(), d.v2.nunique()) > 15: raise ValueError('每個因子需要 2–15 個類別。')
    if inter and len(cells) < d.v1.nunique() * d.v2.nunique(): raise ValueError('有因子組合沒有資料，請改為不含交互作用。')
    typ = int(p.get('ss', '2')); m = smf.ols(f'v0 ~ C(v1, Sum) {"*" if inter else "+"} C(v2, Sum)', d).fit()
    if m.df_resid < 1: raise ValueError('殘差自由度不足。')
    t = sm.stats.anova_lm(m, typ=typ); sse = t.loc['Residual', 'sum_sq']; nm = {'C(v1, Sum)': f1, 'C(v2, Sum)': f2, 'C(v1, Sum):C(v2, Sum)': f'{f1} × {f2}', 'Residual': '殘差'}
    rows = [[nm[i], q['sum_sq'], q['df'], q['sum_sq'] / q['df'], q['F'], q['PR(>F)'], q['sum_sq'] / (q['sum_sq'] + sse) if i != 'Residual' else None] for i, q in t.iterrows() if i != 'Intercept']
    return result(f'雙因子變異數分析（Type {"II" if typ == 2 else "III"}）', len(a), rm, [(f'p：{q[0]}', q[5]) for q in rows[:-1]], [table('ANOVA 表', ['來源', 'SS', 'df', 'MS', 'F', 'p', '偏 η²'], rows), table('細格統計', [f1, f2, 'n', '平均值', 'SD'], cells.values.tolist())],
                  ['交互作用顯著時，主效果應分層解讀。' if inter else '未納入交互作用。'], summary='; '.join(f'{q[0]}: F({q[2]:g}, {rows[-1][2]:g}) = {q[4]:.2f}, {fmt_p(q[5])}' for q in rows[:-1]))

@ext('ancova')
def _(p, alpha, miss):
    import statsmodels.formula.api as smf, statsmodels.api as sm
    y, g, cv = pick(p, 'y', '依變項'), pick(p, 'group', '分組欄位'), pick_many(p, 'x', '共變數'); a, rm = data_for([y, g, *cv], miss); [numeric(a[c]) for c in [y, *cv]]
    d = rename(a, [y, g, *cv]); d.v1 = d.v1.astype(str); lv = level_order(g, d.v1); cs = [f'v{i + 2}' for i in range(len(cv))]
    if not 2 <= len(lv) <= 15: raise ValueError('分組欄位需要 2–15 組。')
    m = smf.ols('v0 ~ C(v1) + ' + ' + '.join(cs), d).fit(); t = sm.stats.anova_lm(m, typ=2); sse = t.loc['Residual', 'sum_sq']; nm = dict(zip(['C(v1)', 'Residual', *cs], [g, '殘差', *cv]))
    rows = [[nm[i], q['sum_sq'], q['df'], q['F'], q['PR(>F)'], q['sum_sq'] / (q['sum_sq'] + sse) if i != 'Residual' else None] for i, q in t.iterrows()]
    at = pd.DataFrame({'v1': lv, **{c: d[c].mean() for c in cs}}); pr = m.get_prediction(at).summary_frame(alpha)
    slope = smf.ols('v0 ~ C(v1) * (' + ' + '.join(cs) + ')', d).fit(); hp = float(sm.stats.anova_lm(m, slope)['Pr(>F)'].iloc[1]); raw = d.groupby('v1').v0.mean(); pv = rows[0][4]
    return result('共變數分析（ANCOVA）', len(a), rm, [(f'F（{g}）', rows[0][3]), ('p', pv), ('偏 η²', rows[0][5]), ('斜率同質性 p', hp)],
                  [table('ANCOVA 表（Type II）', ['來源', 'SS', 'df', 'F', 'p', '偏 η²'], rows), table('調整後平均值（共變數取平均）', [g, '原始平均', '調整後平均', 'SE', 'CI 下限', 'CI 上限'], [[l, raw[l], *pr.iloc[i][['mean', 'mean_se', 'mean_ci_lower', 'mean_ci_upper']]] for i, l in enumerate(lv)])],
                  ['斜率同質性 p < 0.05，各組共變數斜率不同，ANCOVA 結果需謹慎解讀。' if hp < .05 else '未見違反斜率同質性假設。'], pv, alpha)

def pairwise(names, arr, test, how):
    out = []
    for i, j in itertools.combinations(range(len(arr)), 2):
        if np.all(arr[i] == arr[j]): out.append([names[i], names[j], 0., 0., 1.]); continue
        s, pv = test(arr[i], arr[j]); out.append([names[i], names[j], float(np.mean(arr[i] - arr[j])), float(s), float(pv)])
    q = adjust([o[4] for o in out], how); return [[*o, float(k)] for o, k in zip(out, q)]

@ext('rm_anova')
def _(p, alpha, miss):
    xs = pick_many(p, 'x', '重複量測欄位', 2); how = p.get('adjust', 'holm'); a, rm = data_for(xs, miss); X = np.column_stack([numeric(a[c]) for c in xs]); n, k = X.shape
    if n < 3: raise ValueError('至少需要 3 位完整受試者。')
    gm = X.mean(); sst = n * ((X.mean(0) - gm) ** 2).sum(); sss = k * ((X.mean(1) - gm) ** 2).sum(); sse = ((X - gm) ** 2).sum() - sst - sss; d1, d2 = k - 1, (k - 1) * (n - 1)
    if sse <= 1e-12: raise ValueError('殘差變異為零，無法計算 F。')
    F = sst / d1 / (sse / d2); S = np.cov(X, rowvar=False); C = np.eye(k) - 1 / k; D = C @ S @ C; gg = np.trace(D) ** 2 / (d1 * (D ** 2).sum()); hf = min(1, (n * d1 * gg - 2) / (d1 * (n - 1 - d1 * gg))) if n - 1 - d1 * gg > 0 else 1
    pg = stats.f.sf(F, d1 * gg, d2 * gg); rows = [['假設球形', 1., d1, d2, F, stats.f.sf(F, d1, d2)], ['Greenhouse-Geisser', gg, d1 * gg, d2 * gg, F, pg], ['Huynh-Feldt', hf, d1 * hf, d2 * hf, F, stats.f.sf(F, d1 * hf, d2 * hf)]]
    ph = pairwise(xs, X.T, lambda u, v: stats.ttest_rel(u, v), how)
    return result('重複量數變異數分析', n, rm, [('F', F), ('GG 校正 p', pg), ('GG ε', gg), ('偏 η²', sst / (sst + sse))], [table('受試者內效果', ['校正', 'ε', 'df1', 'df2', 'F', 'p'], rows), table('各時點', ['欄位', *DESC_HEADERS], [[c, *desc(a[c])] for c in xs]), table(f'成對 t 事後比較（{ADJ_NAME[how]}）', ['A', 'B', '平均差', 't', 'p', '校正 p'], ph)],
                  ['每列為一位受試者、每欄為一個時點或條件；建議以 Greenhouse-Geisser 校正 p 為準。'], pg, alpha, summary=f'RM-ANOVA F({d1 * gg:.2f}, {d2 * gg:.2f}) = {F:.2f}, {fmt_p(pg)} (GG)')

@ext('friedman')
def _(p, alpha, miss):
    xs = pick_many(p, 'x', '重複量測欄位', 3); how = p.get('adjust', 'holm'); a, rm = data_for(xs, miss); arr = [numeric(a[c]) for c in xs]; q, pv = stats.friedmanchisquare(*arr); W = q / (len(a) * (len(xs) - 1))
    return result('Friedman 檢定', len(a), rm, [('χ²', q), ('df', len(xs) - 1), ('p', pv), ("Kendall's W", W)], [table('各欄位', ['欄位', *DESC_HEADERS], [[c, *desc(a[c])] for c in xs]), table(f'Wilcoxon 事後比較（{ADJ_NAME[how]}）', ['A', 'B', '平均差', 'W', 'p', '校正 p'], pairwise(xs, arr, stats.wilcoxon, how))], ['重複量測的無母數檢定。'], pv, alpha, summary=f'Friedman χ²({len(xs) - 1}) = {q:.2f}, {fmt_p(pv)}, W = {W:.2f}')

@ext('sign')
def _(p, alpha, miss):
    x, y = pick(p, 'x', '第一個欄位'), p.get('y'); mu = numval(p, 'mu', 0.); a, rm = data_for([x, y] if y else [x], miss); d = numeric(a[x]) - (numeric(a[y]) if y else mu); up, dn = int((d > 0).sum()), int((d < 0).sum())
    if up + dn == 0: raise ValueError('所有差值皆為 0。')
    pv = stats.binomtest(up, up + dn).pvalue
    return result('符號檢定（Sign test）', len(a), rm, [('正差', up), ('負差', dn), ('平手', len(a) - up - dn), ('p', pv)], [], ['只使用差值方向，平手不計入；採精確二項分布雙尾檢定。'], pv, alpha)

@ext('mcnemar')
def _(p, alpha, miss):
    x, y = pick(p, 'x', '第一次結果'), pick(p, 'y', '第二次結果'); a, rm = data_for([x, y], miss); u, v = txt(a[x]), txt(a[y]); lv = level_order(x, pd.concat([u, v]))
    if len(lv) != 2: raise ValueError('兩個欄位必須使用相同的兩個類別。')
    ct = pd.crosstab(u, v).reindex(index=lv, columns=lv, fill_value=0); b, c = int(ct.iloc[0, 1]), int(ct.iloc[1, 0])
    if b + c == 0: raise ValueError('沒有不一致的配對，無法檢定。')
    chi = (abs(b - c) - 1) ** 2 / (b + c) if b != c else 0.; pe = stats.binomtest(b, b + c).pvalue; pc = stats.chi2.sf(chi, 1); pv = pe if b + c < 25 else pc
    return result('McNemar 檢定', len(a), rm, [('不一致 b', b), ('不一致 c', c), ('χ²（連續校正）', chi), ('漸近 p', pc), ('精確 p', pe)], [table('配對列聯表', [f'{x} / {y}', *lv], [[i, *ct.loc[i]] for i in lv])], [f'不一致配對 {b + c} 組，判讀採{"精確" if b + c < 25 else "漸近"} p 值。'], pv, alpha)

@ext('cochran')
def _(p, alpha, miss):
    xs = pick_many(p, 'x', '二元欄位', 3); a, rm = data_for(xs, miss); s = a.apply(txt); lv = sorted(pd.unique(s.values.ravel()))
    if len(lv) != 2: raise ValueError('所有欄位必須使用相同的兩個類別。')
    X = (s == lv[1]).to_numpy(dtype=float); k = X.shape[1]; G, L = X.sum(0), X.sum(1); den = k * L.sum() - (L ** 2).sum()
    if den == 0: raise ValueError('每位受試者的結果都一致，無法檢定。')
    q = (k - 1) * (k * (G ** 2).sum() - G.sum() ** 2) / den; pv = stats.chi2.sf(q, k - 1)
    return result("Cochran's Q 檢定", len(a), rm, [('Q', q), ('df', k - 1), ('p', pv)], [table(f'「{lv[1]}」的比例', ['欄位', 'n', '%'], [[c, int(G[i]), 100 * G[i] / len(a)] for i, c in enumerate(xs)])], ['三個以上配對二元結果的比較。'], pv, alpha)

@ext('binomial')
def _(p, alpha, miss):
    x, ev = pick(p, 'x', '類別欄位'), p.get('eventVal'); p0 = numval(p, 'p0', .5); alt = p.get('alt', 'two-sided'); a, rm = data_for([x], miss); s = a[x].astype(str); k, n = int((s == ev).sum()), len(s)
    if not 0 < p0 < 1: raise ValueError('檢定比例需介於 0 與 1。')
    t = stats.binomtest(k, n, p0, alternative=alt); _, lo, hi = pct_ci(k, n, alpha); ex = stats.binomtest(k, n).proportion_ci(1 - alpha)
    return result('單一比例檢定（精確二項）' + ALT_NAME[alt], n, rm, [('次數', k), ('觀察比例', k / n), ('檢定比例', p0), ('p', t.pvalue)], [table(f'{100 * (1 - alpha):g}% 信賴區間', ['方法', '下限', '上限'], [['Wilson', lo, hi], ['Clopper-Pearson', ex.low, ex.high]])], [f'計算「{x} = {ev}」的比例。'], t.pvalue, alpha)

@ext('corr_matrix')
def _(p, alpha, miss):
    xs, cv, how = pick_many(p, 'x', '數值欄位', 2), p.get('cov') or [], p.get('method', 'pearson'); cv = [c for c in cv if c not in xs]
    if len(xs) > 20: raise ValueError('一次最多 20 個欄位。')
    if cv and how == 'kendall': raise ValueError('偏相關僅支援 Pearson 或 Spearman。')
    a, rm = data_for(xs + cv, miss); n = len(a); V = {c: numeric(a[c]) for c in xs + cv}
    if n < 4 + len(cv) or any(np.ptp(v) == 0 for v in V.values()): raise ValueError('有效樣本不足，或有欄位沒有變異。')
    if cv:
        if how == 'spearman': V = {c: stats.rankdata(v) for c, v in V.items()}
        Z = np.column_stack([np.ones(n), *[V[c] for c in cv]]); V = {c: V[c] - Z @ np.linalg.lstsq(Z, V[c], rcond=None)[0] for c in xs}
    M = np.eye(len(xs)); rows = []
    for i, j in itertools.combinations(range(len(xs)), 2):
        u, v = V[xs[i]], V[xs[j]]
        if cv: c = np.corrcoef(u, v)[0, 1]; dof = n - 2 - len(cv); pv = 2 * stats.t.sf(abs(c) * math.sqrt(dof / max(1e-15, 1 - c * c)), dof)
        else: c, pv = {'pearson': stats.pearsonr, 'spearman': stats.spearmanr, 'kendall': stats.kendalltau}[how](u, v)
        M[i, j] = M[j, i] = c; rows.append([xs[i], xs[j], float(c), float(pv)])
    q = adjust([r[3] for r in rows], 'holm'); rows = [[*r, float(k)] for r, k in zip(rows, q)]; f, ax = fig_axes(max(4.5, len(xs) * .7 + 2), max(3.8, len(xs) * .6 + 1.5))
    lab = [wrap_label(c, 22) for c in xs]; sns.heatmap(pd.DataFrame(M, lab, lab), vmin=-1, vmax=1, cmap='vlag', annot=len(xs) <= 12, fmt='.2f', square=True, ax=ax)
    one = len(rows) == 1; r = result(f'{"偏" if cv else ""}相關分析（{how.capitalize()}）', n, rm, [('係數', rows[0][2]), ('p', rows[0][3])] if one else [('配對數', len(rows))], [table('兩兩相關', ['A', 'B', '係數', 'p', 'Holm 校正 p'], rows), table('相關矩陣', ['', *xs], [[c, *M[i]] for i, c in enumerate(xs)])], [f'控制變項：{"、".join(cv)}' if cv else '採所有選定欄位皆完整的個案。'], rows[0][3] if one else None, alpha)
    r['figure'] = fig_png(f); return r

def coef_forest(names, est, lo, hi, xlabel):
    if len(names) > 25 or min(lo) <= 1e-4 or max(hi) >= 1e4: return None
    f, ax = fig_axes(6.5, 1.4 + .42 * len(names)); y = np.arange(len(names))[::-1]; ax.axvline(1, color='#888', ls='--', lw=1)
    ax.errorbar(est, y, xerr=[np.subtract(est, lo), np.subtract(hi, est)], fmt='s', color=NAVY, ms=6, capsize=3, lw=1.5); ax.set_yticks(y, [wrap_label(n, 34) for n in names]); ax.set_xscale('log')
    ax.xaxis.set_major_locator(ticker.LogLocator(base=10, subs=(1, 2, 5))); ax.xaxis.set_major_formatter(ticker.FormatStrFormatter('%g')); ax.xaxis.set_minor_formatter(ticker.NullFormatter()); ax.set_ylim(-.6, len(names) - .4); ax.set_xlabel(xlabel); sns.despine(ax=ax); return fig_png(f)

@ext('mlinreg')
def _(p, alpha, miss):
    import statsmodels.api as sm
    y, xs = pick(p, 'y', '依變項'), pick_many(p, 'x', '自變項'); xs = [x for x in xs if x != y]; a, rm = data_for([y, *xs], miss); X, nm = design(a, xs); Y = numeric(a[y]); m = sm.OLS(Y, sm.add_constant(X, has_constant='add')).fit(); ci = m.conf_int(alpha)
    sy = Y.std(ddof=1); vif = np.diag(np.linalg.inv(np.corrcoef(X, rowvar=False))) if X.shape[1] > 1 else [1.]
    rows = [['截距', m.params[0], m.bse[0], None, m.tvalues[0], m.pvalues[0], *ci[0], None]] + [[c, m.params[i + 1], m.bse[i + 1], m.params[i + 1] * X[:, i].std(ddof=1) / sy, m.tvalues[i + 1], m.pvalues[i + 1], *ci[i + 1], vif[i]] for i, c in enumerate(nm)]
    f, ax = fig_axes(9, 4, 2); ax[0].plot(m.fittedvalues, m.resid, 'o', ms=3.5, color=NAVY, alpha=.7); ax[0].axhline(0, color=GOLD, ls='--'); ax[0].set(xlabel='Fitted values', ylabel='Residuals')
    (o, q), (sl, ic, _) = stats.probplot(m.resid); ax[1].plot(o, q, 'o', ms=3.5, color=NAVY); ax[1].plot(o, sl * o + ic, color=GOLD); ax[1].set(xlabel='Theoretical quantiles', ylabel='Residual quantiles'); sns.despine(fig=f); f.tight_layout()
    dw = float(np.sum(np.diff(m.resid) ** 2) / np.sum(m.resid ** 2)); notes = ['請由殘差圖檢查線性、等變異與常態假設。類別變項以第一個類別為參考組。'] + (['有變項 VIF > 10，共線性偏高。'] if max(vif) > 10 else [])
    r = result('多元線性迴歸', len(a), rm, [('R²', m.rsquared), ('調整後 R²', m.rsquared_adj), ('F', m.fvalue), ('模型 p', m.f_pvalue), ('Durbin-Watson', dw)], [table('迴歸係數', ['變項', 'B', 'SE', '標準化 β', 't', 'p', 'CI 下限', 'CI 上限', 'VIF'], rows)], notes, m.f_pvalue, alpha, summary=f'R² = {m.rsquared:.3f}, F({m.df_model:g}, {m.df_resid:g}) = {m.fvalue:.2f}, {fmt_p(m.f_pvalue)}'); r['figure'] = fig_png(f); return r

def logit(Y, X):
    import statsmodels.api as sm
    s = X.std(axis=0); mu = X.mean(axis=0)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error'); m = sm.Logit(Y, sm.add_constant((X - mu) / s, has_constant='add')).fit(disp=0, maxiter=200)
    except Exception: raise ValueError('羅吉斯迴歸未穩定收斂，可能有完全分離或事件數不足。')
    return m, m.params[1:] / s, m.bse[1:] / s, m.pvalues[1:]

@ext('mlogreg')
def _(p, alpha, miss):
    y, xs = pick(p, 'y', '二元結果'), pick_many(p, 'x', '自變項'); xs = [x for x in xs if x != y]; a, rm = data_for([y, *xs], miss); Y, ev = binary_y(a, y, p.get('eventVal')); X, nm = design(a, xs); m, b, se, pv = logit(Y, X); z = stats.norm.ppf(1 - alpha / 2)
    lo, hi, OR = np.exp(b - z * se), np.exp(b + z * se), np.exp(b); pr = m.predict(); auc = compute_roc(pr, Y.astype(int))[3]; o = np.argsort(pr); g = np.array_split(o, 10); hl = sum((Y[i].sum() - pr[i].sum()) ** 2 / (pr[i].sum() * (1 - pr[i].mean())) for i in g if len(i)); t = [table(f'調整後勝算比（事件 = {ev}）', ['變項', 'β', 'SE', 'OR', 'CI 下限', 'CI 上限', 'p'], [[c, b[i], se[i], OR[i], lo[i], hi[i], pv[i]] for i, c in enumerate(nm)])]
    if len(xs) > 1:
        u = []
        for x in xs:
            X1, n1 = design(a, [x]); _, b1, s1, p1 = logit(Y, X1); u += [[c, math.exp(b1[i]), math.exp(b1[i] - z * s1[i]), math.exp(b1[i] + z * s1[i]), p1[i]] for i, c in enumerate(n1)]
        t.append(table('單變量勝算比（相同樣本）', ['變項', 'OR', 'CI 下限', 'CI 上限', 'p'], u))
    notes = ['OR 為各變項每增加 1 單位（或相對參考組）的勝算比。'] + (['事件數／參數 < 10，估計可能不穩定。'] if min(Y.sum(), len(Y) - Y.sum()) < 10 * len(nm) else [])
    r = result('多變量羅吉斯迴歸', len(a), rm, [('事件數', int(Y.sum())), ('LR χ²', m.llr), ('模型 p', m.llr_pvalue), ('McFadden R²', m.prsquared), ('AUC', auc), ('Hosmer-Lemeshow p', stats.chi2.sf(hl, 8))], t, notes, m.llr_pvalue, alpha); r['figure'] = coef_forest(nm, OR, lo, hi, 'Odds ratio (95% CI)' if alpha == .05 else 'Odds ratio'); return r

@ext('poisson')
def _(p, alpha, miss):
    import statsmodels.api as sm
    y, xs, off = pick(p, 'y', '計數結果'), pick_many(p, 'x', '自變項'), p.get('offset'); xs = [x for x in xs if x not in (y, off)]; a, rm = data_for([y, *xs, *([off] if off else [])], miss); Y = numeric(a[y])
    if np.any(Y < 0) or not np.allclose(Y, Y.round()): raise ValueError('結果必須是非負整數計數。')
    X, nm = design(a, xs); X = sm.add_constant(X, has_constant='add'); o = None
    if off:
        o = numeric(a[off])
        if np.any(o <= 0): raise ValueError('暴露量必須大於 0。')
        o = np.log(o)
    m = sm.GLM(Y, X, family=sm.families.Poisson(), offset=o).fit(); disp = m.pearson_chi2 / m.df_resid; nb = p.get('family') == 'negbin'
    if nb:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore'); m = sm.NegativeBinomial(Y, X, offset=o).fit(disp=0, maxiter=300, start_params=np.r_[m.params, .5])
        if not m.mle_retvals['converged'] or not np.isfinite(m.bse).all(): raise ValueError('負二項模型未收斂。')
    ci = np.exp(m.conf_int(alpha)); rows = [[c, m.params[i + 1], m.bse[i + 1], math.exp(m.params[i + 1]), *ci[i + 1], m.pvalues[i + 1]] for i, c in enumerate(nm)]
    return result('負二項迴歸' if nb else 'Poisson 迴歸', len(a), rm, [('Poisson 離散度', disp), ('AIC', m.aic)] + ([('α 離散參數', m.params[-1])] if nb else []), [table('發生率比', ['變項', 'β', 'SE', 'IRR', 'CI 下限', 'CI 上限', 'p'], rows)], ['離散度明顯大於 1，建議改用負二項迴歸。' if disp > 1.5 and not nb else '離散度接近 1 時 Poisson 假設較合理。'])

@ext('lmm')
def _(p, alpha, miss):
    import statsmodels.api as sm
    y, xs, g, sl = pick(p, 'y', '依變項'), pick_many(p, 'x', '固定效果'), pick(p, 'group', '群集／受試者'), p.get('slope'); xs = [x for x in xs if x not in (y, g)]; a, rm = data_for(list(dict.fromkeys([y, *xs, g, *([sl] if sl else [])])), miss); Y = numeric(a[y]); X, nm = design(a, xs); gg = a[g].astype(str)
    if gg.nunique() < 3 or gg.nunique() == len(a): raise ValueError('群集至少 3 個，且需有重複量測（長格式資料）。')
    Z = sm.add_constant(numeric(a[sl])[:, None], has_constant='add') if sl else None
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter('always'); m = sm.MixedLM(Y, sm.add_constant(X, has_constant='add'), groups=gg.to_numpy(), exog_re=Z).fit(reml=True)
    k = len(nm) + 1; ci = m.conf_int(alpha)[:k]; v0 = float(np.asarray(m.cov_re)[0, 0]); rows = [[c, m.fe_params[i], m.bse_fe[i], m.tvalues[i], m.pvalues[i], *ci[i]] for i, c in enumerate(['截距', *nm])]
    return result('線性混合模型（REML）', len(a), rm, [('群集數', gg.nunique()), ('隨機截距變異', v0), ('殘差變異', m.scale), ('ICC', v0 / (v0 + m.scale))], [table('固定效果', ['變項', 'β', 'SE', 'z', 'p', 'CI 下限', 'CI 上限'], rows)], ['資料需為長格式（每列一次量測）。' + (f'含 {sl} 隨機斜率，ICC 僅供參考。' if sl else '')] + (['模型出現收斂或邊界警告，隨機效果請謹慎解讀。'] if w or not m.converged else []))

def delong(S, y):
    """AUCs and their covariance (DeLong et al. 1988). S: scores, higher = positive."""
    P, N = S[y == 1], S[y == 0]; m, n = len(P), len(N); V10, V01, A = [], [], []
    for j in range(S.shape[1]):
        tz = stats.rankdata(np.r_[P[:, j], N[:, j]]); tx, ty = stats.rankdata(P[:, j]), stats.rankdata(N[:, j])
        V10.append((tz[:m] - tx) / n); V01.append(1 - (tz[m:] - ty) / m); A.append(V10[-1].mean())
    return np.array(A), np.atleast_2d(np.cov(V10)) / m + np.atleast_2d(np.cov(V01)) / n

@ext('roc_multi')
def _(p, alpha, miss):
    y, xs, dr = pick(p, 'y', '二元結果'), pick_many(p, 'x', '指標'), p.get('dir', 'auto'); xs = [x for x in xs if x != y]; a, rm = data_for([y, *xs], miss); Y, ev = binary_y(a, y, p.get('eventVal'))
    if min(Y.sum(), len(Y) - Y.sum()) < 2: raise ValueError('兩種結果各需至少 2 筆。')
    S = np.column_stack([numeric(a[x]) for x in xs]); A, _ = delong(S, Y); fl = np.array([-1. if dr == 'lower' or (dr == 'auto' and v < .5) else 1. for v in A]); D, nm = S * fl, list(xs)
    if p.get('combine') and len(xs) > 1: D = np.column_stack([D, logit(Y, S)[0].predict()]); nm.append('Combined model')
    A, V = delong(D, Y); z = stats.norm.ppf(1 - alpha / 2); rows = []; f, ax = fig_axes(5.2, 4.8)
    for j, c in enumerate(nm):
        fpr, tpr, _, _, _, cut, se, sp, J = compute_roc(D[:, j], Y.astype(int)); s = math.sqrt(max(V[j, j], 0)); low = j < len(xs) and fl[j] < 0
        rows.append([c, A[j], s, max(0, A[j] - z * s), min(1, A[j] + z * s), 2 * stats.norm.sf(abs(A[j] - .5) / s) if s else None, ('≤ ' if low else '≥ ') + f'{cut * (fl[j] if j < len(xs) else 1):.5g}', se, sp, J]); ax.plot(fpr, tpr, lw=1.9, label=f'{wrap_label(c, 26)} (AUC {A[j]:.3f})')
    ax.plot([0, 1], [0, 1], '--', color='#999', lw=1); ax.legend(frameon=False, fontsize=8, loc='lower right'); ax.set(xlabel='1 − Specificity', ylabel='Sensitivity'); sns.despine(ax=ax); t = [table(f'AUC 與最佳切點（陽性 = {ev}）', ['指標', 'AUC', 'SE', 'CI 下限', 'CI 上限', 'p (vs 0.5)', 'Youden 切點', '敏感度', '特異度', 'J'], rows)]; cmp = []
    for i, j in itertools.combinations(range(len(nm)), 2):
        v = V[i, i] + V[j, j] - 2 * V[i, j]
        if v > 1e-14: q = (A[i] - A[j]) / math.sqrt(v); cmp.append([nm[i], nm[j], A[i] - A[j], q, 2 * stats.norm.sf(abs(q))])
    if cmp: t.append(table('DeLong AUC 比較', ['A', 'B', 'AUC 差', 'z', 'p'], cmp))
    r = result('ROC 分析（DeLong）', len(a), rm, [(f'AUC：{r[0]}', r[1]) for r in rows[:4]], t, ['AUC 標準誤採 DeLong 法。' + ('合併模型在同一份資料訓練與評估，AUC 會偏樂觀。' if len(nm) > len(xs) else '')], rows[0][5] if len(nm) == 1 else None, alpha); r['figure'] = fig_png(f); return r

@ext('diagnostic')
def _(p, alpha, miss):
    x, y = pick(p, 'x', '檢驗結果'), pick(p, 'y', '黃金標準'); a, rm = data_for([x, y], miss); T, tv = binary_y(a, x, p.get('testVal')); R, rv = binary_y(a, y, p.get('refVal')); tp, fp, fn, tn = [int(((T == i) & (R == j)).sum()) for i, j in ((1, 1), (1, 0), (0, 1), (0, 0))]
    rows = [[n, *pct_ci(k, m, alpha)] for n, k, m in (('敏感度', tp, tp + fn), ('特異度', tn, tn + fp), ('陽性預測值 PPV', tp, tp + fp), ('陰性預測值 NPV', tn, tn + fn), ('準確率', tp + tn, len(a)), ('盛行率', tp + fn, len(a)))]; c = np.array([tp, fp, fn, tn], float) + (.5 if 0 in (tp, fp, fn, tn) else 0); se, sp = c[0] / (c[0] + c[2]), c[3] / (c[3] + c[1])
    lr1, lr2 = se / (1 - sp), (1 - se) / sp; z = stats.norm.ppf(1 - alpha / 2); s1 = math.sqrt(1 / c[0] - 1 / (c[0] + c[2]) + 1 / c[1] - 1 / (c[1] + c[3])); s2 = math.sqrt(1 / c[2] - 1 / (c[0] + c[2]) + 1 / c[3] - 1 / (c[1] + c[3])); dor = c[0] * c[3] / c[1] / c[2]; s3 = math.sqrt((1 / c).sum())
    rows += [[n, v, v * math.exp(-z * s), v * math.exp(z * s)] for n, v, s in (('陽性概似比 LR+', lr1, s1), ('陰性概似比 LR−', lr2, s2), ('診斷勝算比 DOR', dor, s3))]
    return result('診斷效能 2×2', len(a), rm, [('敏感度', rows[0][1]), ('特異度', rows[1][1]), ('PPV', rows[2][1]), ('NPV', rows[3][1])], [table('列聯表', ['', f'{y} = {rv}（病）', '其他（無病）'], [[f'{x} = {tv}（陽性）', tp, fp], ['其他（陰性）', fn, tn]]), table('診斷指標', ['指標', '估計值', 'CI 下限', 'CI 上限'], rows)], ['比例採 Wilson 信賴區間；PPV／NPV 受盛行率影響。' + ('有細格為 0，概似比加 0.5 校正。' if 0 in (tp, fp, fn, tn) else '')])

@ext('kappa')
def _(p, alpha, miss):
    xs, w = pick_many(p, 'x', '評分者欄位', 2), p.get('weights', 'none'); a, rm = data_for(xs, miss); s = a.apply(txt); al = pd.Series(s.values.ravel()); lv = level_order(xs[0], al); lv += [v for v in dict.fromkeys(al) if v not in lv]; n, k, m = len(a), len(lv), len(xs)
    if not 2 <= k <= 30: raise ValueError('評分類別需為 2–30 種。')
    if m == 2:
        O = pd.crosstab(s[xs[0]], s[xs[1]]).reindex(index=lv, columns=lv, fill_value=0).to_numpy(float) / n; i, j = np.indices((k, k)); d = np.abs(i - j) / (k - 1); W = (i == j) * 1. if w == 'none' else 1 - (d if w == 'linear' else d ** 2); r, c = O.sum(1), O.sum(0); E = np.outer(r, c); po, pe = (W * O).sum(), (W * E).sum()
        if pe >= 1: raise ValueError('評分沒有變異。')
        K = (po - pe) / (1 - pe); wr, wc = W @ c, W.T @ r; se = math.sqrt(max(0, ((O * (W - (wr[:, None] + wc[None, :]) * (1 - K)) ** 2).sum() - (K - pe * (1 - K)) ** 2) / n)) / (1 - pe); s0 = math.sqrt(max(1e-18, (E * (W - (wr[:, None] + wc[None, :])) ** 2).sum() - pe ** 2) / n) / (1 - pe); nm = "Cohen's κ" + ('' if w == 'none' else '（加權）'); t = [table('一致性矩陣', [f'{xs[0]} / {xs[1]}', *lv], [[v, *(O[q] * n).round().astype(int)] for q, v in enumerate(lv)])]
    else:
        N = np.column_stack([(s == v).sum(axis=1) for v in lv]); q = N.sum(0) / (n * m); po = ((N ** 2).sum(1) - m).mean() / (m * (m - 1)); pe = (q ** 2).sum()
        if pe >= 1: raise ValueError('評分沒有變異。')
        K = (po - pe) / (1 - pe); b = q * (1 - q); s0 = se = math.sqrt(2 * (b.sum() ** 2 - (b * (1 - 2 * q)).sum())) / (b.sum() * math.sqrt(n * m * (m - 1))); nm = "Fleiss' κ"; t = [table('整體類別比例', ['類別', '%'], [[v, 100 * q[i]] for i, v in enumerate(lv)])]
    z = stats.norm.ppf(1 - alpha / 2); pv = 2 * stats.norm.sf(abs(K / s0)); word = ['極差', '輕微', '尚可', '中等', '相當好', '幾乎完全一致'][0 if K < 0 else min(5, int(K * 5 - 1e-9) + 1)]
    return result(nm + ' 一致性分析', n, rm, [('κ', K), ('CI 下限', K - z * se), ('CI 上限', min(1, K + z * se)), ('觀察一致率', po), ('p', pv)], t, [f'依 Landis & Koch 分級：{word}。加權 κ 只適用於有順序的類別。'], pv, alpha)

@ext('icc')
def _(p, alpha, miss):
    xs = pick_many(p, 'x', '評分者欄位', 2); a, rm = data_for(xs, miss); X = np.column_stack([numeric(a[c]) for c in xs]); n, k = X.shape
    if n < 3: raise ValueError('至少需要 3 位受試者。')
    gm = X.mean(); msr = k * ((X.mean(1) - gm) ** 2).sum() / (n - 1); msc = n * ((X.mean(0) - gm) ** 2).sum() / (k - 1); sst = ((X - gm) ** 2).sum(); mse = (sst - msr * (n - 1) - msc * (k - 1)) / ((n - 1) * (k - 1)); msw = (sst - msr * (n - 1)) / (n * (k - 1))
    if mse <= 1e-14 or msr == 0: raise ValueError('評分完全一致或沒有受試者間變異，無法估計 ICC 區間。')
    q = 1 - alpha / 2; d1, d2, dw = n - 1, (n - 1) * (k - 1), n * (k - 1); F1, F3 = msr / msw, msr / mse; l1, u1, l3, u3 = F1 / stats.f.ppf(q, d1, dw), F1 * stats.f.ppf(q, dw, d1), F3 / stats.f.ppf(q, d1, d2), F3 * stats.f.ppf(q, d2, d1)
    i2 = (msr - mse) / (msr + (k - 1) * mse + k * (msc - mse) / n); Fj = msc / mse; v = (k - 1) * (n - 1) * (k * i2 * Fj + n * (1 + (k - 1) * i2) - k * i2) ** 2 / ((n - 1) * k ** 2 * i2 ** 2 * Fj ** 2 + (n * (1 + (k - 1) * i2) - k * i2) ** 2); fu, fl = stats.f.ppf(q, n - 1, v), stats.f.ppf(q, v, n - 1)
    l2 = n * (msr - fu * mse) / (fu * (k * msc + (k * n - k - n) * mse) + n * msr); u2 = n * (fl * msr - mse) / (k * msc + (k * n - k - n) * mse + n * fl * msr); f = lambda L: (L - 1) / (L + k - 1); g = lambda r: k * r / (1 + (k - 1) * r)
    rows = [['ICC(1,1) 單向隨機', (msr - msw) / (msr + (k - 1) * msw), f(l1), f(u1), F1, stats.f.sf(F1, d1, dw)], ['ICC(2,1) 雙向隨機・絕對一致', i2, l2, u2, F3, stats.f.sf(F3, d1, d2)], ['ICC(3,1) 雙向混合・一致性', (msr - mse) / (msr + (k - 1) * mse), f(l3), f(u3), F3, stats.f.sf(F3, d1, d2)]]; rows += [[r[0].replace(',1)', f',{k})') + '（平均）', g(r[1]), g(r[2]), g(r[3]), *r[4:]] for r in rows]
    return result('組內相關係數 ICC', n, rm, [('ICC(2,1)', i2), ('CI 下限', l2), ('CI 上限', u2)], [table('ICC 六種形式', ['形式', 'ICC', 'CI 下限', 'CI 上限', 'F', 'p'], rows)], ['每列為一位受試者、每欄為一位評分者。評分者可推論至其他評分者且重視絕對一致時，用 ICC(2,1)。'])

@ext('bland_altman')
def _(p, alpha, miss):
    x, y = pick(p, 'x', '方法 A'), pick(p, 'y', '方法 B'); a, rm = data_for([x, y], miss); u, v = numeric(a[x]), numeric(a[y]); d, m, n = u - v, (u + v) / 2, len(a)
    if n < 3 or d.std() == 0: raise ValueError('需要至少 3 對且差值有變異。')
    b, s = d.mean(), d.std(ddof=1); lo, hi = b - 1.96 * s, b + 1.96 * s; t = stats.t.ppf(1 - alpha / 2, n - 1); e1, e2 = t * s / math.sqrt(n), t * s * math.sqrt(1 / n + 1.96 ** 2 / (2 * (n - 1))); pb = stats.linregress(m, d).pvalue if np.ptp(m) else None; pv = stats.ttest_1samp(d, 0).pvalue
    f, ax = fig_axes(); ax.plot(m, d, 'o', ms=4, color=NAVY, alpha=.7)
    for h, l, st in ((b, 'Bias', '-'), (lo, '−1.96 SD', '--'), (hi, '+1.96 SD', '--')): ax.axhline(h, color=GOLD, ls=st, lw=1.3); ax.annotate(f'{l}: {h:.3g}', (1.01, h), xycoords=('axes fraction', 'data'), va='center', fontsize=8.5)
    ax.set(xlabel='Mean of two methods', ylabel='Difference (A − B)'); sns.despine(ax=ax); r = result('Bland-Altman 一致性分析', n, rm, [('平均偏差', b), ('差值 SD', s), ('LoA 下限', lo), ('LoA 上限', hi), ('比例偏差 p', pb)], [table('估計與信賴區間', ['項目', '估計值', 'CI 下限', 'CI 上限'], [['平均偏差', b, b - e1, b + e1], ['一致性界限下限', lo, lo - e2, lo + e2], ['一致性界限上限', hi, hi - e2, hi + e2]])], [f'差值 = {x} − {y}；偏差是否為 0：{fmt_p(pv)}。界限是否可接受需依臨床標準判斷。']); r['figure'] = fig_png(f); return r

@ext('power')
def _(p, alpha, miss):
    from statsmodels.stats.power import TTestIndPower, TTestPower, FTestAnovaPower, NormalIndPower
    d = p.get('design', 'ttest2'); solve = p.get('solve', 'n'); pw = numval(p, 'power', .8); n = numval(p, 'n', 50); val = lambda k, v: numval(p, k, v); za = stats.norm.ppf(1 - alpha / 2)
    if not alpha < pw < 1: raise ValueError('檢定力需介於 α 與 1 之間。')
    if d in ('ttest2', 'paired'):
        e = abs(val('d', .5)); T = TTestIndPower() if d == 'ttest2' else TTestPower(); K = 'nobs1' if d == 'ttest2' else 'nobs'; pf = lambda N: T.power(e, N, alpha)
    elif d == 'anova': e = val('f', .25); k = int(val('k', 3)); pf = lambda N: FTestAnovaPower().power(e, N * k, alpha, k_groups=k)
    elif d == 'prop2':
        a, b = val('p1', .3), val('p2', .5)
        if not (0 < a < 1 and 0 < b < 1): raise ValueError('比例需介於 0 與 1。')
        e = abs(2 * math.asin(math.sqrt(a)) - 2 * math.asin(math.sqrt(b))); pf = lambda N: NormalIndPower().power(e, N, alpha)
    elif d == 'corr':
        c = val('r', .3)
        if not -1 < c < 1: raise ValueError('r 需介於 −1 與 1。')
        e = abs(math.atanh(c)); pf = lambda N: stats.norm.cdf(e * math.sqrt(max(N - 3, 0)) - za) + stats.norm.cdf(-e * math.sqrt(max(N - 3, 0)) - za)
    else:
        h, er = val('hr', .7), val('er', .5)
        if h <= 0 or not 0 < er <= 1: raise ValueError('HR 需大於 0，事件比例需介於 0 與 1。')
        e = abs(math.log(h)); pf = lambda N: stats.norm.cdf(math.sqrt(2 * N * er / 4) * e - za) + stats.norm.cdf(-math.sqrt(2 * N * er / 4) * e - za)
    if not e > 0: raise ValueError('效果量不可為 0。')
    if solve == 'n':
        lo, hi = 3, 6
        while pf(hi) < pw:
            lo, hi = hi, hi * 2
            if hi > 2e7: raise ValueError('效果量太小，所需樣本數過大。')
        while hi - lo > 1:
            mid = (lo + hi) // 2; lo, hi = (lo, mid) if pf(mid) >= pw else (mid, hi)
        n = lo if pf(lo) >= pw else hi
    if n < 3: raise ValueError('樣本數至少為 3。')
    unit, mult = ('每組', 2) if d in ('ttest2', 'prop2', 'logrank') else ('每組', int(val('k', 3))) if d == 'anova' else ('對', 1) if d == 'paired' else ('總數', 1); act = float(pf(n)); f, ax = fig_axes(); N = np.unique(np.linspace(4, max(12, n * 2), 60).astype(int)); ax.plot(N, [float(pf(q)) for q in N], color=NAVY, lw=2); ax.axhline(pw if solve == 'n' else .8, color=GOLD, ls='--', lw=1); ax.plot([n], [act], 'o', color=GOLD); ax.set(xlabel='Sample size' + (' per group' if mult > 1 else ''), ylabel='Power', ylim=(0, 1.03)); sns.despine(ax=ax)
    r = result('樣本數與檢定力', int(n * mult), 0, [(f'樣本數（{unit}）', int(n)), ('總計', int(n * mult)), ('檢定力', act), ('α（雙尾）', alpha)], [], ['兩組設計假設 1:1 分配；未計入流失，實務上請再加 10–20%。']); r['figure'] = fig_png(f); return r

def analyze_ext(r):
    f = EXT.get(r.get('method'))
    if f is None: raise ValueError('不支援的分析方法。')
    alpha = float(r.get('alpha', .05))
    if not 0 < alpha < .5: raise ValueError('顯著水準無效。')
    try: return f(r.get('p') or {}, alpha, r.get('missing', 'drop'))
    finally: plt.close('all')


# ---------------------------------------------------------------- survival add-ons used by engine.py
def cox_extras(a, x, status, z, model, fit, labels, strata):
    """Likelihood-ratio test, concordance and Schoenfeld-type proportional hazards check."""
    t = numeric(a[x]); lr = 2 * (fit.llf - model.loglike(np.zeros(z.shape[1]))); rows = [['概似比檢定 LR χ²', lr, z.shape[1], stats.chi2.sf(lr, z.shape[1])]]; tables = []
    if len(t) <= 5000 and not strata:
        eta = z @ fit.params; good = tie = tot = 0
        for i in np.where(status == 1)[0]:
            c = (t > t[i]) | ((t == t[i]) & (status == 0)); tot += c.sum(); good += (eta[i] > eta[c]).sum(); tie += (eta[i] == eta[c]).sum()
        if tot: rows.append(['C-index', (good + .5 * tie) / tot, None, None])
    tables.append(table('模型適合度', ['指標', '數值', 'df', 'p'], rows)); res = np.asarray(fit.schoenfeld_residuals); ok = np.isfinite(res).all(axis=1) & (status == 1); out = []
    if ok.sum() > 2:
        g = stats.rankdata(t[ok]); g = g - g.mean(); V = np.atleast_2d(fit.cov_params()); d = ok.sum(); sc = d * res[ok] @ V
        for i, l in enumerate(labels):
            q = (g @ sc[:, i]) ** 2 / (d * V[i, i] * (g @ g)); pv = stats.chi2.sf(q, 1); out.append([l, q, pv, '可能違反' if pv < .05 else '未見違反'])
        tables.append(table('比例風險假設檢查（Schoenfeld 殘差，rank 時間）', ['變數', 'χ²', 'p', '判讀'], out))
    return tables


# ---------------------------------------------------------------- seaborn gallery
CATS = ('strip', 'swarm', 'boxen', 'point', 'barmean')
FIGURE_LEVEL = ('catplot', 'displot', 'relplot', 'lmplot', 'pairplot', 'pairgrid', 'jointplot', 'jointgrid', 'facetgrid', 'clustermap')

def plot_ext(r):
    typ, p = r['type'], r.get('p') or {}
    size = bounded(r, 'fontSize', 8, 30); W = bounded(r, 'width', 3, 12); H = bounded(r, 'height', 3, 10); dpi = int(bounded(r, 'dpi', 150, 600)); notes = []; removed = 0
    font = r.get('font', 'DejaVu Sans')
    if font == 'custom': font_manager.fontManager.addfont('/customfont'); font = font_manager.FontProperties(fname='/customfont').get_name()
    colors = r['colors']; col0 = r['color']; plt.close('all'); x, y, hue, col = (p.get(k) or None for k in ('x', 'y', 'hue', 'col')); vs = p.get('vars') or []; kind = p.get('kind')
    with plt.rc_context(), warnings.catch_warnings(record=True) as ws:
        warnings.simplefilter('always'); sns.set_theme(style='ticks', context='paper', rc={'font.family': font, 'font.size': size, 'axes.labelsize': size, 'axes.titlesize': size + 1, 'xtick.labelsize': size - 1, 'ytick.labelsize': size - 1, 'legend.fontsize': size - 1, 'legend.title_fontsize': size - 1, 'svg.fonttype': 'path'})
        try:
            if typ == 'palette': a = pd.DataFrame({'i': range(6)})
            elif typ in ('heatmap', 'clustermap', 'pairplot', 'pairgrid'):
                if len(vs) < 2: raise ValueError('請至少選擇 2 個數值欄位。')
                if typ in ('pairplot', 'pairgrid') and len(vs) > 6: raise ValueError('配對圖最多 6 個變數。')
                a, removed = data_for(list(dict.fromkeys([*vs, *([hue] if hue else [])])), r.get('missing', 'drop')); [numeric(a[c]) for c in vs]
            else:
                if not x or (typ in CATS + ('line', 'resid', 'catplot', 'relplot', 'lmplot', 'jointplot', 'jointgrid', 'objects') and not y): raise ValueError('請選擇 X 與 Y 欄位。')
                use = list(dict.fromkeys(c for c in (x, y if y else None, hue, col) if c)); a, removed = data_for(use, r.get('missing', 'drop'))
                if y: numeric(a[y])
                if typ in ('line', 'kde', 'ecdf', 'rug', 'resid', 'displot', 'relplot', 'lmplot', 'jointplot', 'jointgrid', 'facetgrid'): numeric(a[x])
            order = None
            if typ in CATS + ('catplot',):
                order = level_order(x, a[x].astype(str)); a[x] = a[x].astype(str)
                if len(order) > 30: raise ValueError('類別圖的 X 軸最多 30 組。')
            for c in (hue, col):
                if c and c in a and c != x:
                    if a[c].nunique() > 12: raise ValueError(f'「{c}」類別太多（最多 12）。')
                    a[c] = pd.Categorical(a[c].astype(str), level_order(c, a[c].astype(str)))
            if hue: ho = list(a[hue].cat.categories) if hue != x else order
            H_ = dict(hue=hue, palette=colors[:len(ho)], hue_order=ho) if hue else {}
            swarmy = typ == 'swarm' or (typ == 'catplot' and kind == 'swarm')
            if swarmy and len(a) > 1500: raise ValueError('蜂群圖最多 1,500 筆，請改用帶狀圖。')
            err = {'ci': ('ci', 95), 'se': ('se', 1), 'sd': ('sd', 1), 'none': None}[p.get('err', 'ci')]; est = p.get('est', 'mean'); C = dict(H_) if hue else dict(color=col0); alpha = r.get('opacity', 65) / 100; g = None
            fc = dict(col=col, col_wrap=3 if a[col].nunique() > 3 else None) if col else {}
            if typ in FIGURE_LEVEL: hgt = min(H, 5) if not col else min(H, 3.6); asp = W / H
            else: fig, ax = plt.subplots(figsize=(W, H))
            if typ == 'objects' and not is_num(a[x]): a[x] = pd.Categorical(a[x].astype(str), level_order(x, a[x].astype(str)))
            if typ == 'strip': sns.stripplot(data=a, x=x, y=y, order=order, dodge=bool(hue and hue != x), alpha=alpha, size=r.get('pointSize', 4), ax=ax, **C)
            elif typ == 'swarm': sns.swarmplot(data=a, x=x, y=y, order=order, dodge=bool(hue and hue != x), size=r.get('pointSize', 4), ax=ax, **C)
            elif typ == 'boxen': sns.boxenplot(data=a, x=x, y=y, order=order, ax=ax, **C)
            elif typ == 'point': sns.pointplot(data=a, x=x, y=y, order=order, errorbar=err, estimator=est, capsize=.12, dodge=.3 if hue and hue != x else False, seed=1, ax=ax, **C)
            elif typ == 'barmean': sns.barplot(data=a, x=x, y=y, order=order, errorbar=err, estimator=est, capsize=.15, seed=1, ax=ax, **C)
            elif typ == 'line': sns.lineplot(data=a, x=x, y=y, errorbar=err, estimator=est, seed=1, marker='o', ax=ax, **C)
            elif typ == 'kde': sns.kdeplot(data=a, x=x, y=y, fill=True, alpha=.4 if not y else .8, common_norm=False, ax=ax, **C)
            elif typ == 'ecdf': sns.ecdfplot(data=a, x=x, ax=ax, **C)
            elif typ == 'rug': sns.kdeplot(data=a, x=x, ax=ax, common_norm=False, **C); sns.rugplot(data=a, x=x, ax=ax, height=.06, **C)
            elif typ == 'resid': sns.residplot(data=a, x=x, y=y, color=col0, ax=ax, scatter_kws={'alpha': alpha, 's': r.get('pointSize', 4) ** 2}); ax.set_ylabel(f'Residuals of {y}')
            elif typ == 'heatmap':
                M = a[vs].corr(method=p.get('corr', 'pearson')); sns.heatmap(M, vmin=-1, vmax=1, cmap=p.get('cmap', 'vlag'), annot=len(vs) <= 12, fmt='.2f', square=True, ax=ax, annot_kws={'size': size - 2})
            elif typ == 'clustermap':
                if len(a) > 2000: raise ValueError('階層聚類最多 2,000 列。')
                if any(np.ptp(numeric(a[c])) == 0 for c in vs): raise ValueError('有欄位沒有變異，無法標準化。')
                g = sns.clustermap(a[vs], z_score=1, cmap=p.get('cmap', 'vlag'), center=0, figsize=(W, H), yticklabels=False); fig = g.figure; g.ax_heatmap.set_ylabel('Samples')
            elif typ == 'catplot':
                kw = dict(errorbar=err, seed=1) if kind in ('bar', 'point') else {}; g = sns.catplot(data=a, x=x, y=y, kind=kind or 'strip', order=order, height=hgt, aspect=asp, **kw, **C, **fc)
            elif typ == 'displot': g = sns.displot(data=a, x=x, kind=kind or 'hist', height=hgt, aspect=asp, **C, **fc)
            elif typ == 'relplot': g = sns.relplot(data=a, x=x, y=y, kind=kind or 'scatter', height=hgt, aspect=asp, **C, **fc)
            elif typ == 'lmplot': g = sns.lmplot(data=a, x=x, y=y, height=hgt, aspect=asp, seed=1, scatter_kws={'alpha': alpha, 's': 16}, **(H_ if hue else {}), **fc) if hue else sns.lmplot(data=a, x=x, y=y, height=hgt, aspect=asp, seed=1, scatter_kws={'alpha': alpha, 's': 16, 'color': col0}, line_kws={'color': '#1c2028'}, **fc)
            elif typ == 'pairplot': g = sns.pairplot(a, vars=vs, height=min(2.6, 12 / len(vs)), diag_kind='kde' if hue else 'hist', plot_kws={'alpha': alpha, 's': 14, **({} if hue else {'color': col0})}, diag_kws={} if hue else {'color': col0}, **H_)
            elif typ == 'pairgrid': g = sns.PairGrid(a, vars=vs, height=min(2.6, 12 / len(vs)), **H_); k = {} if hue else {'color': col0}; g.map_upper(sns.scatterplot, s=12, alpha=alpha, **k); g.map_lower(sns.kdeplot, **k); g.map_diag(sns.histplot, **k); g.add_legend() if hue else None
            elif typ == 'jointplot': g = sns.jointplot(data=a, x=x, y=y, kind=kind or 'scatter', height=min(H + 1, 8), **(H_ if hue and kind in (None, 'scatter', 'kde', 'hist') else {'color': col0}))
            elif typ == 'jointgrid': g = sns.JointGrid(data=a, x=x, y=y, height=min(H + 1, 8), **H_); k = {} if hue else {'color': col0}; g.plot_joint(sns.scatterplot, alpha=alpha, s=20, **k); g.plot_marginals(sns.boxplot, **k)
            elif typ == 'facetgrid':
                if not col: raise ValueError('請選擇分面欄位。')
                g = sns.FacetGrid(a, height=hgt, aspect=1.1, **H_, **fc)
                k = {} if hue else {'color': col0}
                if y: g.map_dataframe(sns.scatterplot, x=x, y=y, s=16, alpha=alpha, **k)
                else: g.map_dataframe(sns.histplot, x=x, **k)
                if hue: g.add_legend()
            elif typ == 'objects':
                import seaborn.objects as so
                q = so.Plot(a, x=x, y=y, color=hue) if hue else so.Plot(a, x=x, y=y); mk = {} if hue else {'color': col0}; num = is_num(a[x])
                q = q.add(so.Dots(alpha=alpha, **mk), *([] if num else [so.Jitter(.3)])); q = q.add(so.Line(**mk), so.PolyFit(1)) if num else q.add(so.Range(**mk), so.Est(errorbar='ci', seed=1)).add(so.Dot(pointsize=8, **mk), so.Agg())
                if hue: q = q.scale(color=dict(zip(ho, colors)))
                q.on(ax).plot()
                for lg in fig.legends: lg.set_bbox_to_anchor((1.0, .5)); lg.set_loc('center left')
            elif typ == 'palette':
                sets = r.get('palettes') or {'current': colors[:6]}; ax.set_axis_off()
                for i, (n, cs) in enumerate(sets.items()):
                    for j, c in enumerate(cs): ax.add_patch(plt.Rectangle((j, -i), .95, .72, color=c))
                    ax.text(-.2, -i + .36, n, ha='right', va='center')
                ax.set_xlim(-2.4, max(len(c) for c in sets.values())); ax.set_ylim(-len(sets) + .8, 1)
            else: raise ValueError('不支援的圖表類型。')
            if g is not None: fig = g.figure
            t = r.get('title') or ''
            if g is not None:
                if t: fig.suptitle(wrap_label(t, 50), y=1.03, fontsize=r.get('titleSize', size + 2))
                if typ not in ('pairplot', 'pairgrid', 'clustermap') and (r.get('xlabel') or r.get('ylabel')): g.set_axis_labels(r.get('xlabel') or x, r.get('ylabel') or y or 'Count')
            elif typ != 'palette':
                ax.set_title(wrap_label(t, 44), fontsize=r.get('titleSize', size + 2))
                if r.get('xlabel'): ax.set_xlabel(r['xlabel'])
                elif typ != 'heatmap': ax.set_xlabel(wrap_label(x, 40))
                if r.get('ylabel'): ax.set_ylabel(r['ylabel'])
                if typ != 'heatmap':
                    sns.despine(ax=ax)
                    for q, f in (('x', ax.set_xlim), ('y', ax.set_ylim)):
                        if r.get(q + 'min') is not None or r.get(q + 'max') is not None:
                            if q == 'y' or not order: f(r.get(q + 'min'), r.get(q + 'max'))
            if order and max(map(len, order)) * len(order) > 45:
                for q in fig.axes: q.tick_params(axis='x', labelrotation=30); [l.set_horizontalalignment('right') for l in q.get_xticklabels()]
            if typ not in FIGURE_LEVEL: fig.tight_layout()
            out = {}; fig.canvas.draw(); bb = fig.get_tightbbox(fig.canvas.get_renderer())
            if bb.width * bb.height * dpi ** 2 > 34000000: raise ValueError('輸出圖片過大，請縮小尺寸或降低 DPI。')
            for f in ('png', 'svg', 'pdf'): b = io.BytesIO(); fig.savefig(b, format=f, dpi=dpi, facecolor='white', bbox_inches='tight'); out[f] = b.getvalue()
            b = io.BytesIO(); Image.open(io.BytesIO(out['png'])).convert('RGB').save(b, format='TIFF', compression='tiff_lzw', dpi=(dpi, dpi)); out['tiff'] = b.getvalue()
            if any('Glyph' in str(w.message) for w in ws): notes.append('目前字型可能缺少中文字元，請上傳支援中文的 TTF／OTF 後重繪。')
            sz = fig.get_size_inches()
            return {**{k: base64.b64encode(v).decode() for k, v in out.items()}, 'n': len(a) if typ != 'palette' else 0, 'removed': removed, 'notes': notes, 'dpi': dpi, 'width': round(float(sz[0]), 1), 'height': round(float(sz[1]), 1), 'seaborn': sns.__version__}
        finally: plt.close('all')


_base_dispatch = dispatch
def dispatch(r):
    op = r.get('op')
    if op == 'quality': return quality()
    if op == 'clean': return clean(r)
    if op == 'cutpoint': return cutpoint(r)
    if op == 'analyze_ext': return analyze_ext(r)
    if op == 'plot_ext': return plot_ext(r)
    return _base_dispatch(r)
