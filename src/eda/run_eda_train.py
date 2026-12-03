"""V3 학습 동 EDA와 표본 대표성. 기존 모델·목표·결과는 변경하지 않는다.

    python src/model/nested_v3.py build
    python src/eda/run_eda_train.py
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))
from eda import load, run_eda  # noqa: E402

OUT = ROOT / 'reports/v3/eda'
TABLES = ROOT / 'results/nested_v3/tables'
GANGNAM3 = ['강남구', '서초구', '송파구']


def filter_training(raw, train, excluded, cutoff):
    """Allowlisted training dongs first, then the V3 official-index cutoff."""
    if train & excluded:
        raise ValueError('Training and excluded dongs overlap')
    group = raw['자치구'] + '|' + raw['법정동']
    selected = raw.loc[group.isin(train)].copy()
    months = pd.to_datetime(selected['계약일'], errors='raise').dt.to_period('M').astype('int64')
    selected = selected.loc[months.le(cutoff)].copy()
    if selected.empty:
        raise ValueError('No training transactions')
    return selected


def compare_cells(universe, included):
    """One equally weighted cell per row; retained means present in the V3 table.

    Shares use all cells in each group as denominator (missing flags are not
    positives). Medians omit missing household counts; known counts are exported.
    """
    if not universe.index.is_unique or not included.cell_id.is_unique:
        raise ValueError('Duplicate cell identity')
    ids = set(included.cell_id)
    if not ids <= set(universe.index):
        raise ValueError('Model cells outside the pre-built training universe')
    if not set(included.dong_id) <= set(universe.dong_id):
        raise ValueError('Model table contains non-training dongs')
    if not included.set_index('cell_id').dong_id.eq(universe.loc[included.cell_id, 'dong_id']).all():
        raise ValueError('Model cell/dong identity mismatch')
    retained = universe.index.isin(ids)
    records = []
    for flag in (True, False):
        g = universe.loc[retained == flag]
        households = pd.to_numeric(g['세대수'], errors='coerce')
        brand = pd.to_numeric(g['단지명_상위10브랜드'], errors='coerce')
        records.append(dict(
            has_y=flag, cells=len(g), universe_cells=len(universe),
            retained_cells=int(retained.sum()),
            retained_pct=100 * retained.mean(),
            households_known=int(households.notna().sum()),
            households_median=households.median(),
            households_ge1000_pct=100 * households.ge(1000).mean(),
            brand_known=int(brand.notna().sum()),
            top10_brand_pct=100 * brand.eq(1).mean(),
            gangnam3_pct=100 * g['자치구'].isin(GANGNAM3).mean(),
        ))
    return pd.DataFrame(records)


def selection_bias(raw, index, tables):
    """Reuse V3 cell identities, static aggregation and approval-month eligibility.

    The denominator includes coordinate-missing cells, if their completion month
    is known and <= regime start. It is the observed transaction universe, not a
    census of apartments that never transacted during the source period.
    """
    sys.path.insert(0, str(ROOT / 'src/cells'))
    import build_cells as c
    cfg, target, feat = [c.read_config(n) for n in ('cells', 'target', 'features')]
    d = c.prepare(raw, target, index)
    # Keep V3's snapshot precedence: pre-completion rows can otherwise change
    # the modal approval date and incorrectly remove retained model cells.
    clean = d.loc[d.exclusion_reason.eq('')]
    static, _ = c.static_features(clean, feat)
    extra = d.loc[~d.complex_id.isin(static.index)]
    if not extra.empty:
        fallback, _ = c.static_features(extra, feat)
        static = pd.concat([static, fallback])
    rows = []
    for r in c.read_config('regime')['regimes']:
        features = c.features_at(d, static, r, cfg, feat)
        universe = features.loc[features.cell_exclusion.eq('')]
        for method in ('window', 'slope'):
            key = r['id'] + '_' + method
            included = pd.read_csv(tables / f'{key}.csv.xz', usecols=['cell_id', 'dong_id'])
            result = compare_cells(universe, included)
            result.insert(0, 'method', method)
            result.insert(0, 'regime_name', r['name'])
            result.insert(0, 'regime', r['id'])
            rows.append(result)
    return pd.concat(rows, ignore_index=True)


def plot_selection(bias, regimes, path, subtitle):
    from eda import plots
    import matplotlib.pyplot as plt
    plots.setup()
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.6))
    x = np.arange(len(regimes))
    for method, marker in [('window', 'o'), ('slope', 's')]:
        label = '창' if method == 'window' else '기울기'
        subset = bias.loc[bias.method.eq(method)]
        yes = subset.loc[subset.has_y].set_index('regime').loc[regimes.id]
        no = subset.loc[~subset.has_y].set_index('regime').loc[regimes.id]
        axes[0].plot(x, yes.retained_pct, marker=marker, label=label)
        for offset, values, color, group in [(-.10, yes, plots.BLUE, 'y 있음'), (.10, no, plots.ORANGE, 'y 없음')]:
            axes[1].plot(x + offset, values.households_median, marker=marker,
                         ls='-' if method == 'window' else '--', color=color, label=f'{label} · {group}')
    axes[0].set(title='국면 시작에 준공된 셀 중 V3 표에 남은 비율', ylabel='셀 비율(%)', ylim=(0, 100))
    axes[1].set(title='y 있음/없음 집단의 세대수 중앙값', ylabel='세대수(세대)')
    for ax in axes:
        ax.set_xticks(x, regimes.name, rotation=20)
        ax.legend(loc='upper left', ncol=2)
        ax.grid(axis='x', visible=False)
    fig.tight_layout()
    plots._note(fig, '셀 단위·동일 가중. 분모는 학습 거래에서 관측된 준공 셀이며 미거래 단지 전수는 아님. y 있음 = V3 분석표 포함.')
    return plots._save(fig, path, subtitle=subtitle)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tables', type=pathlib.Path, default=TABLES)
    p.add_argument('--output', type=pathlib.Path, default=OUT)
    a = p.parse_args()
    sys.path.insert(0, str(ROOT / 'src/model'))
    import nested_v3 as N
    train, excluded = N.eligible_groups()
    official_path = ROOT / 'data/external/rone_apt_trade_index_seoul_raw.csv'
    official = pd.read_csv(official_path, dtype={'ym': str})
    index = pd.Series(official['서울'].to_numpy(float),
                      index=pd.PeriodIndex(pd.to_datetime(official.ym, format='%Y%m'), freq='M').asi8).dropna()
    cutoff = int(index.index.max())
    # Fail before producing a partial report if the 12 V3 tables are absent.
    regimes = load.load_regimes()
    table_paths = [a.tables / f'{rid}_{method}.csv.xz' for rid in regimes.id for method in ('window', 'slope')]
    for path in table_paths:
        if not path.is_file():
            raise FileNotFoundError(f'{path}: 먼저 python src/model/nested_v3.py build 실행')
    raw = filter_training(load.read_raw(), train, excluded, cutoff)
    d = load.prepare(raw, regimes)
    d.attrs['원본_열'] = list(raw.columns)
    T, S = run_eda.compute(d, regimes)
    run_eda.write_tables(T, S, out=a.output)
    last = str(pd.Period(ordinal=cutoff, freq='M'))
    subtitle = f'학습 동 {len(train)}개 기준 · {len(raw):,}건 · {S["데이터"]["첫_계약일"]:%Y-%m}~{last}'
    figs = run_eda.make_figures(d, regimes, T, out=a.output, subtitle=subtitle)
    bias = selection_bias(raw, index, a.tables)
    bias.to_csv(a.output / 'selection_bias.csv', index=False, encoding='utf-8-sig', float_format='%.8g')
    plot_selection(bias, regimes, a.output / 'figures/12_표본_대표성.png', subtitle)
    inputs = [load.DATA, official_path, ROOT / 'data/splits/dong_assignments_v3.csv',
              *sorted((ROOT / 'config').glob('*.yaml')), *table_paths]
    scripts = [*sorted((ROOT / 'src/eda').glob('*.py')), ROOT / 'src/cells/build_cells.py',
               ROOT / 'src/model/nested_v3.py']
    manifest = dict(scope='train only', train_dongs=len(train), excluded_dongs=len(excluded),
                    excluded_test_rows=0, rows=len(raw), official_index_last_month=last,
                    figure_count=len(figs) + 1, seed=N.SEED,
                    input_sha256={str(p.relative_to(ROOT)): N.v1.sha(p) for p in inputs},
                    source_sha256={str(p.relative_to(ROOT)): N.v1.sha(p) for p in scripts},
                    selection_universe='Observed training cells completed by regime start, including missing coordinates',
                    selection_snapshot='V3 clean-transaction static snapshot; raw-only complexes use their observed snapshot',
                    has_y_definition='cell_id present in the fixed V3 analysis table (target and feature eligibility)',
                    share_denominator='All cells in each group; missing is not positive; medians omit missing')
    (a.output / 'provenance.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'학습 동 {len(train)}개, {len(raw):,}건; EDA 그림 {len(figs)}개 + 대표성 그림 1개', flush=True)
    print(bias.loc[bias.regime.eq('down') & bias.method.eq('window')].to_string(index=False), flush=True)


if __name__ == '__main__':
    main()
