"""Optional MLP benchmark with the same V3 outer group folds.

Fixed architecture and training budget, no outer-fold tuning. A fixed epoch
budget avoids sklearn's row-random early-stopping split across legal dongs.
"""
import pathlib
import sys
import inspect

import numpy as np
import pandas as pd
from sklearn.neural_network import MLPRegressor
from sklearn.metrics import r2_score
from threadpoolctl import threadpool_limits

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
from v3_hyperparam import N, load_table, folds

TABLES = [f'{r}_window' for r in ('up1', 'corr', 'up2', 'down', 'rec', 'up3')]


def run():
    rows = []
    for key in TABLES:
        d = load_table(key)
        pred = pd.Series(np.nan, index=d.index)
        weighted_fit = False
        assigned = pd.Series(-1, index=d.index, dtype=int)
        for fold, (tr, va) in enumerate(folds(d)):
            assigned.loc[va.index] = fold
            x, z, cats, _ = N.fit_design(tr, va, 'baseline')
            prep = N.f.prep(x, cats)
            xt, zv = prep.fit_transform(x), prep.transform(z)
            model = MLPRegressor(hidden_layer_sizes=(64, 32), activation='relu',
                                 solver='adam', random_state=N.SEED,
                                 max_iter=300, early_stopping=False,
                                 n_iter_no_change=300)
            weighted_fit = 'sample_weight' in inspect.signature(model.fit).parameters
            kwargs = {'sample_weight': tr.weight.to_numpy()} if weighted_fit else {}
            model.fit(xt, tr.y.to_numpy(), **kwargs)
            pred.loc[va.index] = model.predict(zv)
        assert np.isfinite(pred).all()
        saved = pd.read_csv(N.OUT/'evaluation'/key/'outer_predictions.csv.xz')
        saved = d[['cell_id', 'y', 'weight']].merge(
            saved[['cell_id', 'outer_fold', 'b1', 'catboost']], on='cell_id', validate='one_to_one')
        assert len(saved) == len(d)
        assert np.array_equal(saved.outer_fold.to_numpy(), assigned.to_numpy())
        for family, p in [('mlp', pred), ('b1', saved.b1), ('catboost', saved.catboost)]:
            rows.append(dict(table=key, model=family, cells=len(d),
                             weighted_fit=weighted_fit if family == 'mlp' else True,
                             R2=float(r2_score(d.y, p, sample_weight=d.weight)),
                             **N.v1.metric_values(d.y, p, d.weight)))
        print(key, flush=True)
    out = ROOT/'reports/v3/mlp'
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out/'metrics.csv', index=False, encoding='utf-8-sig')


if __name__ == '__main__':
    with threadpool_limits(limits=1):
        run()
