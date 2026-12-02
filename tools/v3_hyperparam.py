"""V3 supplementary diagnostics. Outer folds are never used for model selection."""
import argparse
import pathlib
import sys

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold
from threadpoolctl import threadpool_limits

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src/model'))
import nested_v3 as N

TABLES = ('up2_window', 'down_window', 'up3_window')
OUT = ROOT/'reports/v3/hyperparam'
GRIDS = {
    'ridge': ('alpha', [.01, .1, 1, 10, 100, 1000, 10000], {}),
    'random_forest': ('max_depth', [2, 4, 6, 8, 12, None],
                      dict(n_estimators=150, min_samples_leaf=10, max_features=.6)),
    'catboost': ('depth', [2, 4, 6, 8, 10],
                 dict(iterations=300, learning_rate=.05, l2_leaf_reg=5)),
}
CB = dict(depth=6, iterations=300, learning_rate=.05, l2_leaf_reg=5)


def load_table(key):
    d = pd.read_csv(N.OUT/'tables'/f'{key}.csv.xz').sort_values('cell_id').reset_index(drop=True)
    allowed, excluded = N.eligible_groups()
    assert d.cell_id.is_unique and set(d.dong_id) <= allowed
    assert not set(d.dong_id) & excluded
    assert np.isfinite(d[['y', 'weight']]).all().all() and d.weight.gt(0).all()
    saved = N.OUT/'evaluation'/key/'outer_predictions.csv.xz'
    if saved.exists():
        p = pd.read_csv(saved).sort_values('cell_id').reset_index(drop=True)
        assert d.cell_id.equals(p.cell_id) and d.dong_id.equals(p.dong_id)
        assert np.allclose(d.y, p.y) and np.allclose(d.weight, p.weight)
        expected = np.full(len(d), -1)
        for i, (_, b) in enumerate(GroupKFold(N.OUTER).split(d, groups=d.dong_id)):
            expected[b] = i
        assert np.array_equal(expected, p.outer_fold.to_numpy()), key
    return d


def folds(d):
    for a, b in GroupKFold(N.OUTER).split(d, groups=d.dong_id):
        tr, va = d.iloc[a], d.iloc[b]
        assert not set(tr.dong_id) & set(va.dong_id)
        yield tr, va


def error_parts(d, pred):
    p = np.asarray(pred)
    assert p.shape == (len(d),) and np.isfinite(p).all()
    return np.array([np.sum(d.weight * (d.y - p)**2), d.weight.sum()])


def pooled(parts):
    sse, weight = np.sum(parts, axis=0)
    return float(np.sqrt(sse / weight))


def fit_pair(tr, va, family, params):
    x, z, cats, _ = N.fit_design(tr, va, 'baseline')
    model, prep = N.fit_model(tr, x, cats, family, params)
    if prep is not None:
        x, z = prep.transform(x), prep.transform(z)
    return model, x, z


def validation_curve(d, key):
    rows = []
    for family, (param, values, fixed) in GRIDS.items():
        for v in values:
            train, val = [], []
            for tr, va in folds(d):
                model, x, z = fit_pair(tr, va, family, {**fixed, param: v})
                train.append(error_parts(tr, model.predict(x)))
                val.append(error_parts(va, model.predict(z)))
            rows.append(dict(table=key, family=family, param=param,
                             value='None' if v is None else str(v),
                             train_RMSE=pooled(train), val_RMSE=pooled(val),
                             v3_candidate=any(g[param] == v for g in N.GRID[family])))
    return rows


def iteration_curve(d, key):
    steps = list(range(25, 1001, 25))
    train = {i: [] for i in steps}
    val = {i: [] for i in steps}
    for tr, va in folds(d):
        model, x, z = fit_pair(tr, va, 'catboost', {**CB, 'iterations': 1000})
        # Pool preserves categorical feature metadata for staged prediction.
        from catboost import Pool
        _, _, cats, _ = N.fit_design(tr, va, 'baseline')
        px, pz = Pool(x, cat_features=cats), Pool(z, cat_features=cats)
        for i, a, b in zip(steps, model.staged_predict(px, eval_period=25),
                          model.staged_predict(pz, eval_period=25)):
            train[i].append(error_parts(tr, a))
            val[i].append(error_parts(va, b))
    return [dict(table=key, iterations=i, train_RMSE=pooled(train[i]),
                 val_RMSE=pooled(val[i])) for i in steps]


def learning_curve(d, key):
    fractions = [.2, .4, .6, .8, 1.]
    rows = []
    for fraction in fractions:
        train, val, sizes = [], [], []
        for tr, va in folds(d):
            rng = np.random.default_rng(N.SEED)
            groups = rng.permutation(sorted(tr.dong_id.unique()))
            selected = groups[:max(1, int(np.ceil(len(groups)*fraction)))]
            sub = tr[tr.dong_id.isin(selected)]
            model, x, z = fit_pair(sub, va, 'catboost', CB)
            train.append(error_parts(sub, model.predict(x)))
            val.append(error_parts(va, model.predict(z)))
            sizes.append(len(sub))
        rows.append(dict(table=key, train_fraction=fraction, train_cells_mean=np.mean(sizes),
                         train_RMSE=pooled(train), val_RMSE=pooled(val)))
    return rows


def run(keys):
    OUT.mkdir(parents=True, exist_ok=True)
    for fn in (validation_curve, iteration_curve, learning_curve):
        rows = []
        for key in keys:
            rows.extend(fn(load_table(key), key))
            print(fn.__name__, key, flush=True)
        name = {'validation_curve': 'validation_curves', 'iteration_curve': 'iteration_curve',
                'learning_curve': 'learning_curve'}[fn.__name__]
        path = OUT/f'{name}.csv'
        fresh = pd.DataFrame(rows)
        if path.exists():
            old = pd.read_csv(path, dtype={'value': str} if name == 'validation_curves' else None,
                              keep_default_na=False)
            fresh = pd.concat([old[~old.table.isin(keys)], fresh], ignore_index=True)
        fresh.to_csv(path, index=False, encoding='utf-8-sig')


def plot():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    sys.path.insert(0, str(ROOT/'src'))
    from eda.plots import setup
    setup()
    v = pd.read_csv(OUT/'validation_curves.csv', dtype={'value': str}, keep_default_na=False)
    i = pd.read_csv(OUT/'iteration_curve.csv')
    l = pd.read_csv(OUT/'learning_curve.csv')
    assert all(set(frame.table) == set(TABLES) for frame in (v, i, l)), 'Run all three tables first'
    dest = ROOT/'reports/v3/figures'
    dest.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(3, 3, figsize=(14, 11), constrained_layout=True)
    for row, key in enumerate(TABLES):
        for col, family in enumerate(GRIDS):
            ax = axes[row, col]
            g = v[(v.table == key) & (v.family == family)].reset_index(drop=True)
            xs = g.value.astype(float).to_numpy() if family == 'ridge' else np.arange(len(g))
            if family == 'ridge':
                ax.set_xscale('log')
            ax.plot(xs, g.train_RMSE, 'o--', label='Train')
            ax.plot(xs, g.val_RMSE, 'o-', label='Outer validation')
            j = int(g.val_RMSE.idxmin())
            ax.scatter(xs[j], g.val_RMSE.iloc[j], s=100, facecolors='none', edgecolors='black')
            for k in xs[g.v3_candidate.astype(str).str.lower().eq('true')]:
                ax.axvline(k, color='gray', linestyle=':', alpha=.6)
            ax.set_xticks(xs, ['∞' if x == 'None' else x for x in g.value], rotation=30)
            ax.set_title(f'{key} / {family}')
            ax.set_xlabel(g.param.iloc[0])
            ax.set_ylabel('Weighted RMSE (pp)')
            if row == col == 0:
                ax.legend()
    fig.savefig(dest/'fig4_validation_curves.png', dpi=160)
    plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(12, 5), constrained_layout=True)
    for n, key in enumerate(TABLES):
        for ax, frame, x in ((axes[0], i, 'iterations'), (axes[1], l, 'train_fraction')):
            g = frame[frame.table.eq(key)].sort_values(x)
            ax.plot(g[x], g.val_RMSE, color=f'C{n}', label=key)
            ax.plot(g[x], g.train_RMSE, '--', color=f'C{n}')
            ax.set_xlabel(x)
            ax.set_ylabel('Weighted RMSE (pp)')
    axes[0].axvline(300, color='gray', linestyle=':')
    axes[0].legend(title='Solid: validation; dashed: train')
    fig.savefig(dest/'fig5_learning_curves.png', dpi=160)
    plt.close(fig)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage', choices=['run', 'plot'])
    p.add_argument('--table', choices=TABLES)
    args = p.parse_args()
    with threadpool_limits(limits=1):
        if args.stage == 'run':
            run([args.table] if args.table else TABLES)
        else:
            plot()
