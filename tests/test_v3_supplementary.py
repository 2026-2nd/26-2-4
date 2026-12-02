"""Unit checks for supplementary V3 diagnostics."""
import pathlib
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]/'tools'))
from v3_hyperparam import error_parts, pooled, folds
from v3_fairness import errors, group_labels


def test_pooled_rmse_weights_not_fold_average():
    a = pd.DataFrame({'y': [0., 2.], 'weight': [1., 3.]})
    b = pd.DataFrame({'y': [1.], 'weight': [2.]})
    assert pooled([error_parts(a, [1., 0.]), error_parts(b, [1.])]) == pytest.approx(np.sqrt(13/6))


def test_group_folds_keep_dongs_together():
    d = pd.DataFrame({'dong_id': np.repeat(np.arange(10), 3)})
    seen = []
    for tr, va in folds(d):
        assert not set(tr.dong_id) & set(va.dong_id)
        seen.extend(va.index)
    assert sorted(seen) == list(d.index)


def test_group_bias_sign_and_weights():
    assert errors([1., 3.], [3., 2.], [1., 2.]) == pytest.approx({'RMSE': np.sqrt(2), 'bias': 0.})


def test_group_boundaries():
    d = pd.DataFrame({'세대수': [299, 300, 999, 1000, np.nan],
                      '단지명_상위10브랜드': [0, 1, 0, 1, np.nan],
                      '자치구': ['강남구', '서초구', '송파구', '종로구', None]})
    g = group_labels(d)
    assert g['households'].iloc[:4].tolist() == ['<300', '300-999', '300-999', '>=1000']
    assert g['households'].isna().sum() == 1
    assert g['district'].iloc[:4].tolist() == ['Gangnam3']*3 + ['other']
