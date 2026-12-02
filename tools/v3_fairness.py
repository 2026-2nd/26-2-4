"""Supplementary V3 group error diagnostics; no model refitting."""
import argparse
import pathlib
import sys

import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src/model'))
import nested_v3 as N

TABLES = [f'{r}_{m}' for m in ('window', 'slope')
          for r in ('up1', 'corr', 'up2', 'down', 'rec', 'up3')]


def errors(y, pred, weight):
    residual = np.asarray(pred, dtype=float) - np.asarray(y, dtype=float)
    return dict(RMSE=float(np.sqrt(np.average(residual**2, weights=weight))),
                bias=float(np.average(residual, weights=weight)))


def group_labels(d):
    size = pd.to_numeric(d['세대수'], errors='coerce')
    brand = pd.to_numeric(d['단지명_상위10브랜드'], errors='coerce')
    district = d['자치구'].astype('string')
    return {
        'households': pd.cut(size, [-np.inf, 300, 1000, np.inf],
                             right=False, labels=['<300', '300-999', '>=1000']).astype('string'),
        'brand': brand.map({0: 'non-brand', 1: 'top10'}).astype('string'),
        'district': district.map(lambda s: 'Gangnam3' if s in
                                 ('강남구', '서초구', '송파구') else 'other',
                                 na_action='ignore').astype('string'),
    }


def run():
    rows = []
    allowed, excluded = N.eligible_groups()
    for key in TABLES:
        d = pd.read_csv(N.OUT / 'tables' / f'{key}.csv.xz')
        p = pd.read_csv(N.OUT / 'evaluation' / key / 'outer_predictions.csv.xz')
        cols = ['cell_id', '세대수', '단지명_상위10브랜드', '자치구']
        assert set(d.cell_id) == set(p.cell_id)
        d = p.merge(d[cols], on='cell_id', validate='one_to_one')
        assert set(d.dong_id) <= allowed and not set(d.dong_id) & excluded
        assert d.outer_fold.between(0, N.OUTER - 1).all()
        assert d.groupby('dong_id').outer_fold.nunique().eq(1).all()
        for dimension, labels in group_labels(d).items():
            for label, g in d.groupby(labels.fillna('missing')):
                for model in ('inner_selected', 'b1'):
                    rows.append(dict(table=key, dimension=dimension, group=label,
                                     model=model, cells=len(g), dongs=g.dong_id.nunique(),
                                     weight_sum=g.weight.sum(),
                                     **errors(g.y, g[model], g.weight)))
    out = ROOT / 'reports/v3/fairness'
    out.mkdir(parents=True, exist_ok=True)
    result = pd.DataFrame(rows)
    result.to_csv(out / 'group_errors.csv', index=False, encoding='utf-8-sig')
    plot(result, out)


def plot(result, out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(3, 2, figsize=(13, 12), constrained_layout=True)
    for ax, key in zip(axes.flat, [t for t in TABLES if t.endswith('_window')]):
        d = result[result.table.eq(key)].copy()
        d['label'] = d.dimension + ': ' + d.group
        d.pivot(index='label', columns='model', values='RMSE').plot.barh(ax=ax)
        ax.set_title(key)
        ax.set_xlabel('Weighted RMSE (pp)')
        ax.set_ylabel('')
    fig.savefig(out / 'group_errors.png', dpi=160)
    plt.close(fig)


if __name__ == '__main__':
    run()
