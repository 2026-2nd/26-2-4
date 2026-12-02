"""Train-only scope and independently computed selection-bias denominators."""
import pathlib
import sys

import numpy as np
import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from eda import load, run_eda_train as train


def test_training_filter_excludes_holdout_unknown_and_post_index_rows():
    raw = pd.DataFrame({'자치구': ['A'] * 5, '법정동': ['train', 'test', 'unknown', 'train', 'train'],
                        '계약일': ['2026-08-31', 'invalid', 'invalid', '2026-09-01', '2017-01-01']})
    result = train.filter_training(raw, {'A|train'}, {'A|test'}, pd.Period('2026-08', 'M').ordinal)
    assert result.index.tolist() == [0, 4]
    with pytest.raises(ValueError, match='overlap'):
        train.filter_training(raw, {'A|train'}, {'A|train'}, 0)


def universe():
    return pd.DataFrame({'dong_id': ['A|train'] * 4, '세대수': [1200, 100, 50, np.nan],
                         '단지명_상위10브랜드': [1, 0, 0, np.nan],
                         '자치구': ['강남구', '강남구', '중구', '중구']},
                        index=pd.Index(['a', 'b', 'c', 'd'], name='cell_id'))


def test_selection_counts_each_cell_once_and_reports_missing_denominators():
    included = pd.DataFrame({'cell_id': ['a'], 'dong_id': ['A|train']})
    result = train.compare_cells(universe(), included).set_index('has_y')
    yes, no = result.loc[True], result.loc[False]
    assert yes.cells + no.cells == 4
    assert yes.retained_pct == 25
    assert yes.households_median == 1200
    assert no.households_median == 75
    assert no.households_known == 2 and no.brand_known == 2
    assert yes.households_ge1000_pct == 100
    assert no.gangnam3_pct == pytest.approx(100 / 3)
    assert no.top10_brand_pct == 0


def test_selection_rejects_duplicate_foreign_or_misidentified_cells():
    for ids, dongs, message in [(['a', 'a'], ['A|train'] * 2, 'Duplicate'),
                                (['x'], ['A|train'], 'outside'),
                                (['a'], ['A|test'], 'non-training')]:
        with pytest.raises(ValueError, match=message):
            train.compare_cells(universe(), pd.DataFrame({'cell_id': ids, 'dong_id': dongs}))


def test_selection_denominator_uses_v3_completion_month(monkeypatch, tmp_path):
    sys.path.insert(0, str(ROOT / 'src/cells'))
    import build_cells as c
    # Two observed cells with known completion, one not yet built, one unknown.
    raw = load.read_raw().iloc[:4].copy()
    raw['번지'] = ['1', '2', '3', '4']
    raw['단지명'] = ['A', 'B', 'C', 'D']
    raw['계약일'] = '2026-01-01'
    raw['연식_기준'] = '사용승인일'
    raw['사용승인일'] = ['2000-01-01', '2021-10-31', '2021-11-01', '']
    raw['건축년도'] = ['2000', '2021', '2021', '']
    raw['세대수'] = ['1200', '100', '50', '10']
    # Coordinate absence belongs in the denominator, not a hidden pre-filter.
    raw.loc[raw.index[1], ['위도', '경도']] = ''
    index = pd.Series([100.], index=[c.month('2026-01')])
    prepared = c.prepare(raw, c.read_config('target'), index)
    monkeypatch.setattr(c, 'access_at', lambda points, date, radius: pd.DataFrame(index=points.index))
    original_config = c.read_config
    r = next(r for r in original_config('regime')['regimes'] if r['id'] == 'down')
    monkeypatch.setattr(c, 'read_config', lambda name: {'regimes': [r]} if name == 'regime' else original_config(name))
    included = prepared.iloc[:1][['cell_id', 'dong_id']]
    for method in ('window', 'slope'):
        included.to_csv(tmp_path / f'down_{method}.csv.xz', index=False)
    result = train.selection_bias(raw, index, tmp_path)
    assert result.universe_cells.eq(2).all()
    assert result.retained_pct.eq(50).all()
    assert result.loc[~result.has_y, 'households_median'].eq(100).all()


def test_saved_train_report_has_matching_v3_scope_and_complete_selection_grid():
    import json
    out = ROOT / 'reports/v3/eda'
    manifest = json.loads((out / 'provenance.json').read_text())
    summary = json.loads((out / 'summary.json').read_text())
    assert manifest['train_dongs'] == summary['데이터']['법정동_수'] == 255
    assert manifest['excluded_test_rows'] == 0
    assert manifest['rows'] == summary['데이터']['행']
    assert summary['데이터']['끝_계약일'][:7] == manifest['official_index_last_month']
    assert len(list((out / 'figures').glob('*.png'))) == manifest['figure_count'] == 12
    bias = pd.read_csv(out / 'selection_bias.csv')
    assert len(bias) == 24
    assert not bias.duplicated(['regime', 'method', 'has_y']).any()
    assert set(bias.regime) == set(load.load_regimes().id)
    metrics = pd.read_csv(ROOT / 'reports/v3/metrics_all.csv').query("model == 'b0'").set_index('table')
    for (rid, method), group in bias.groupby(['regime', 'method']):
        yes = group.loc[group.has_y].iloc[0]
        assert group.cells.sum() == yes.universe_cells
        assert yes.cells == yes.retained_cells == metrics.loc[f'{rid}_{method}', 'cells']
        assert yes.retained_pct == pytest.approx(100 * yes.cells / yes.universe_cells)


def test_selection_preserves_v3_snapshot_when_precompletion_rows_have_different_approval(monkeypatch, tmp_path):
    sys.path.insert(0, str(ROOT / 'src/cells'))
    import build_cells as c
    raw = load.read_raw().iloc[:4].copy()
    for name in ['자치구', '법정동', '번지', '단지명', '전용면적(㎡)']:
        raw[name] = raw[name].iloc[0]
    raw['계약일'] = '2026-01-01'
    raw['사용승인일'] = ['2000-01-01'] + ['2022-01-01'] * 3
    raw['연식_기준'] = ['사용승인일'] + ['준공 전 거래'] * 3
    raw['세대수'] = ['600'] + ['900'] * 3
    index = pd.Series([100.], index=[c.month('2026-01')])
    prepared = c.prepare(raw, c.read_config('target'), index)
    monkeypatch.setattr(c, 'access_at', lambda points, date, radius: pd.DataFrame(index=points.index))
    original_config = c.read_config
    r = next(r for r in original_config('regime')['regimes'] if r['id'] == 'down')
    monkeypatch.setattr(c, 'read_config', lambda name: {'regimes': [r]} if name == 'regime' else original_config(name))
    for method in ('window', 'slope'):
        prepared.iloc[:1][['cell_id', 'dong_id']].to_csv(tmp_path / f'down_{method}.csv.xz', index=False)
    result = train.selection_bias(raw, index, tmp_path)
    assert result.universe_cells.eq(1).all()
    assert result.retained_pct.eq(100).all()
    assert result.loc[result.has_y, 'households_median'].eq(600).all()
