"""V3 바깥 fold 예측으로 성능표와 기준선 대비 개선의 법정동 단위 짝지은 부트스트랩 구간을 계산한다."""
import pathlib, numpy as np, pandas as pd
ROOT = pathlib.Path(__file__).resolve().parents[1]
E = ROOT/'results/nested_v3/evaluation'
OUT = ROOT/'reports/v3'; OUT.mkdir(parents=True, exist_ok=True)
MODELS = ['b0', 'b1', 'ridge', 'random_forest', 'catboost', 'inner_selected']
rng = np.random.default_rng(20261130); B = 1000
rows, met = [], []
for p in sorted(E.glob('*/outer_predictions.csv.xz')):
    key = p.parent.name; d = pd.read_csv(p)
    m = pd.read_csv(p.parent/'metrics.csv'); met.append(m)
    y, w = d.y.values, d.weight.values
    var = np.average((y-np.average(y, weights=w))**2, weights=w)
    se = {k: (y-d[k].values)**2 for k in MODELS}
    dongs = d.dong_id.unique(); idx = {g: np.flatnonzero(d.dong_id.values == g) for g in dongs}
    draws = {('inner_selected', 'b1'): [], ('inner_selected', 'b0'): [], ('ridge', 'b1'): [], ('catboost', 'ridge'): []}
    for _ in range(B):
        t = np.concatenate([idx[g] for g in rng.choice(dongs, len(dongs))])
        r = {k: np.sqrt(np.average(se[k][t], weights=w[t])) for k in ('b0', 'b1', 'ridge', 'catboost', 'inner_selected')}
        for a, b in draws: draws[(a, b)].append(r[a]-r[b])
    row = dict(table=key, cells=len(d), dongs=len(dongs))
    for k in MODELS:
        row[f'R2_{k}'] = 1-np.average(se[k], weights=w)/var
    for (a, b), v in draws.items():
        lo, hi = np.percentile(v, [2.5, 97.5]); row[f'{a}-{b}_lo'] = lo; row[f'{a}-{b}_hi'] = hi
    row['selected_families'] = ','.join(pd.read_csv(p.parent/'outer_choices.csv').query("model=='inner_selected'").family)
    rows.append(row)
pd.concat(met).to_csv(OUT/'metrics_all.csv', index=False, encoding='utf-8-sig')
r = pd.DataFrame(rows); r.to_csv(OUT/'perf_bootstrap.csv', index=False, encoding='utf-8-sig')
pd.set_option('display.width', 250); pd.set_option('display.max_columns', 40)
print(r.round(3).to_string())
