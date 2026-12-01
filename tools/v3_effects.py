"""V3 학습 셀로 특성 효과를 같은 사양(baseline)으로 추정한다. 재검토용 분석이며 V3 산출물을 바꾸지 않는다.
- Ridge: V3 final inner score에서 baseline 사양 중 최적 alpha. 표준화 계수(1 SD당 %p), 법정동 단위 부트스트랩 500회.
- CatBoost: baseline 사양 중 최적 depth, 학습 셀 전체 적합, 최대 2,000셀 SHAP. 방향 = 가중 Spearman(특성값, SHAP).
- 효과 인정: Ridge 95% 구간이 0을 포함하지 않고, SHAP 방향(|rho|>=0.1)과 부호가 같을 때.
"""
import json, pathlib, sys
import numpy as np, pandas as pd
from catboost import CatBoostRegressor, Pool
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src/model'))
import nested_v3 as N
from scipy.stats import rankdata

OUT = ROOT/'reports/v3'; OUT.mkdir(parents=True, exist_ok=True)
TABLES = [f'{r}_{m}' for m in ('window', 'slope') for r in ('up1', 'corr', 'up2', 'down', 'rec', 'up3')]
B = 500
rng = np.random.default_rng(20261130)


def wspearman(a, b, w):
    ok = np.isfinite(a) & np.isfinite(b)
    a, b, w = rankdata(a[ok]), rankdata(b[ok]), w[ok]
    if a.std() == 0 or b.std() == 0: return np.nan
    ma, mb = np.average(a, weights=w), np.average(b, weights=w)
    return np.average((a-ma)*(b-mb), weights=w) / np.sqrt(np.average((a-ma)**2, weights=w)*np.average((b-mb)**2, weights=w))



rows = []
for key in TABLES:
    d = pd.read_csv(N.OUT/'tables'/f'{key}.csv.xz').sort_values('cell_id').reset_index(drop=True)
    sc = pd.read_csv(N.OUT/'evaluation'/key/'inner_scores.csv')
    fin = sc[(sc.stage == 'final') & (sc.variant == 'baseline')]
    famcol = 'family' if 'family' in fin else 'model'
    gi = {fam: int(fin[fin[famcol] == fam].sort_values('rmse' if 'rmse' in fin else 'RMSE').iloc[0].grid_index) for fam in ('ridge', 'catboost')}
    x, _, cats, _ = N.fit_design(d, d, 'baseline')
    nums = [c for c in x if c not in cats and not c.endswith('_missing')]
    # Ridge point estimate + dong bootstrap
    model, prep = N.fit_model(d, x, cats, 'ridge', N.GRID['ridge'][gi['ridge']])
    names = list(prep.get_feature_names_out())
    pick = [names.index('numeric__'+c) for c in nums]
    point = model.coef_[pick]
    dongs = d.dong_id.unique(); idx = {g: np.flatnonzero(d.dong_id.values == g) for g in dongs}
    boots = []
    for _ in range(B):
        take = np.concatenate([idx[g] for g in rng.choice(dongs, len(dongs), replace=True)])
        db = d.iloc[take].reset_index(drop=True)
        xb, _, cb, _ = N.fit_design(db, db, 'baseline')
        mb, pb = N.fit_model(db, xb, cb, 'ridge', N.GRID['ridge'][gi['ridge']])
        nb = list(pb.get_feature_names_out())
        boots.append([mb.coef_[nb.index('numeric__'+c)] for c in nums])
    boots = np.array(boots)
    lo, hi = np.percentile(boots, [2.5, 97.5], axis=0)
    # CatBoost SHAP direction
    cb_model, _ = N.fit_model(d, x, cats, 'catboost', N.GRID['catboost'][gi['catboost']])
    ix = np.sort(np.random.default_rng(1).choice(len(d), min(2000, len(d)), replace=False))
    sv = cb_model.get_feature_importance(Pool(x.iloc[ix], cat_features=cats), type='ShapValues', thread_count=2)
    w = d.weight.values[ix]
    for j, c in enumerate(nums):
        k = list(x.columns).index(c)
        rho = wspearman(pd.to_numeric(x[c].iloc[ix], errors='coerce').values.astype(float), sv[:, k], w)
        rsign = int(np.sign(point[j])) if (lo[j] > 0 or hi[j] < 0) else 0
        ssign = int(np.sign(rho)) if np.isfinite(rho) and abs(rho) >= 0.1 else 0
        rows.append(dict(table=key, regime=key.split('_')[0], method=key.split('_')[1], feature=c,
                         ridge_coef=point[j], ci_low=lo[j], ci_high=hi[j], ridge_sign=rsign,
                         shap_rho=rho, shap_abs=np.average(abs(sv[:, k]), weights=w), shap_sign=ssign,
                         effect=rsign if rsign == ssign else 0, ridge_alpha=N.GRID['ridge'][gi['ridge']]['alpha'],
                         cb_depth=N.GRID['catboost'][gi['catboost']]['depth'], cells=len(d), dongs=len(dongs)))
    print(key, 'done', flush=True)
e = pd.DataFrame(rows); e.to_csv(OUT/'effects_baseline.csv', index=False, encoding='utf-8-sig')

# 유형 판정
def typ(down, up):
    if down > 0 and up > 0: return '전천후형'
    if down > 0: return '방어형'
    if down < 0 and up > 0: return '공격형'
    if down < 0 and up < 0: return '취약형'
    if down == 0 and up == 0: return '효과 미확인'
    return '혼합/유보'
out = []
for (m, ftr), g in e.groupby(['method', 'feature']):
    s = g.set_index('regime').effect
    ups = [s.get(r, 0) for r in ('up1', 'up2', 'up3')]
    up = 1 if sum(v > 0 for v in ups) >= 2 else (-1 if sum(v < 0 for v in ups) >= 2 else 0)
    dn = s.get('down', 0); cr = s.get('corr', 0)
    dn_c = dn if cr in (0, dn) else 0  # 조정기 포함: 반대 부호면 유보
    if dn == 0 and cr != 0: dn_c = cr
    out.append(dict(method=m, feature=ftr, up1=ups[0], up2=ups[1], up3=ups[2], up_effect=up, down=dn, corr=cr, rec=s.get('rec', 0),
                    type_without_corr=typ(dn, up), type_with_corr=typ(dn_c, up)))
t = pd.DataFrame(out); t.to_csv(OUT/'types_baseline.csv', index=False, encoding='utf-8-sig')
print(t.to_string())
