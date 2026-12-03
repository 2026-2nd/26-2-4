"""Validate supplementary outputs and summarize actual computed results."""
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'reports/v3'


def run():
    v = pd.read_csv(OUT/'hyperparam/validation_curves.csv', dtype={'value': str},
                    keep_default_na=False)
    i = pd.read_csv(OUT/'hyperparam/iteration_curve.csv')
    l = pd.read_csv(OUT/'hyperparam/learning_curve.csv')
    f = pd.read_csv(OUT/'fairness/group_errors.csv')
    m = pd.read_csv(OUT/'mlp/metrics.csv')
    assert len(v) == 54 and len(i) == 120 and len(l) == 15
    for d in (v, i, l):
        assert np.isfinite(d[['train_RMSE','val_RMSE']]).all().all()
        assert (d[['train_RMSE','val_RMSE']] >= 0).all().all()
    assert f.table.nunique() == 12 and set(f.dimension) == {'households','brand','district'}
    assert np.isfinite(f[['RMSE','bias']]).all().all()
    assert len(m) == 18 and np.isfinite(m[['RMSE','R2','Spearman']]).all().all()
    assert set(m.model) == {'b1','catboost','mlp'}
    a = pd.read_csv(OUT/'types_baseline.csv')
    b = pd.read_csv(OUT/'robustness/types_extended.csv')
    c = pd.read_csv(OUT/'robustness/types_equal_weight.csv')
    assert len(a) == 24 and len(b) >= 24 and len(c) == 24
    t = a[['method','feature','type_without_corr']].rename(columns={'type_without_corr':'baseline'})
    for label, d in [('extended',b),('equal_weight',c)]:
        t = t.merge(d[['method','feature','type_without_corr']].rename(
            columns={'type_without_corr':label}), on=['method','feature'], validate='one_to_one')
    assert len(t) == len(a)
    t.to_csv(OUT/'robustness/type_comparison.csv',index=False,encoding='utf-8-sig')
    lines = ['# V3 모델 보조 실험 결과', '',
             '기존 V3 결과를 변경하지 않는 추가 진단이다. 동일한 학습 동과 외부 fold를 사용했다.',
             '외부 fold 곡선은 진단에만 활용하며 기존 모델을 다시 선택하지 않는다.', '',
             '## 모델 선택 이유',
             '- b0: 서울과 같은 움직임을 가정하는 무정보 기준. 가중 평균이 0에 가까우면 R²도 0에 가깝다.',
             '- b1: 자치구별 가중평균 기준. 추가 특성의 설명력을 판단한다.',
             '- Ridge: L2 규제로 상관된 특성의 추정을 안정화하는 선형 해석 기준.',
             '- RF: 배깅 기반 비선형 관계와 상호작용 비교.',
             '- CatBoost: 범주형·수치형 결측 처리 및 부스팅 기반 정형 데이터 모델.',
             '- MLP는 고정 구조의 보조 비교이며, 주 모델의 변경 근거로 사용하지 않는다.',
             '- 안쪽 3-fold 검증은 선택, 바깥 5-fold는 평가 역할이다. 독립 외부 시험은 아니다.', '',
             '## 하이퍼파라미터 진단',
             '![검증 곡선](../figures/fig4_validation_curves.png)',
             '그림: 같은 외부 fold의 학습·검증 가중 RMSE. 간격 확대는 과적합 가능성, 양쪽 오차가 높으면 과소적합 가능성을 나타낸다.',
             '![반복 및 학습 곡선](../figures/fig5_learning_curves.png)',
             '그림: CatBoost 반복 수 및 학습 법정동 비율별 가중 RMSE.', '',
             '| 표 | 모델 | 검증 최저 설정 | 학습 RMSE | 검증 RMSE | V3 후보 최저 RMSE |',
             '|---|---|---|---:|---:|---:|']
    for (key, family), g in v.groupby(['table','family']):
        r = g.loc[g.val_RMSE.idxmin()]
        candidate = g.loc[g.v3_candidate.astype(str).str.lower().eq('true'),'val_RMSE'].min()
        lines.append(f'| {key} | {family} | {r.value} | {r.train_RMSE:.3f} | {r.val_RMSE:.3f} | {candidate:.3f} |')
    lines += ['', 'RF의 무제한 깊이 진단은 잎 최소 표본 10을 고정하므로 V3 무제한 후보(20)와 정확히 같은 설정은 아니다.',
              '', '## 반복 수 및 학습 데이터 양', '',
              '| 표 | 검증 최저 반복 수 | 최저 RMSE | 300회 RMSE | 동 20% RMSE | 동 100% RMSE |',
              '|---|---:|---:|---:|---:|---:|']
    for key,g in i.groupby('table'):
        r = g.loc[g.val_RMSE.idxmin()]
        z = l[l.table.eq(key)].set_index('train_fraction').val_RMSE
        lines.append(f'| {key} | {r.iterations} | {r.val_RMSE:.3f} | {g.loc[g.iterations.eq(300),"val_RMSE"].iloc[0]:.3f} | {z.loc[.2]:.3f} | {z.loc[1.]:.3f} |')
    lines += ['', '## 강건성', '기존 baseline 후보 설정을 고정하고 통제변수 추가 및 동일 가중치를 비교한다. 효과 추정은 학습 동 전체에 대한 기술적 분석이다.', '',
              '| 방식 | 특성 | baseline | extended | 동일 가중치 |','|---|---|---|---|---|']
    for r in t.itertuples(index=False):
        lines.append(f'| {r.method} | {r.feature} | {r.baseline} | {r.extended} | {r.equal_weight} |')
    core = t[t.feature.isin(['연식_개월_a','세대수','단지명_상위10브랜드'])]
    for scenario in ('extended','equal_weight'):
        count = int(core[scenario].eq('공격형').sum())
        lines.append(f'\n{scenario}: 핵심 3특성 × 2방식 중 {count}/{len(core)}에서 공격형 유지.')
    lines += ['', '## 집단별 오차', '![집단별 오차](../fairness/group_errors.png)',
              '동일 외부 fold의 선택 모델과 b1의 집단별 가중 RMSE 및 편향(예측−실제). 관측된 차이는 인과 또는 차별의 증거가 아니다.', '',
              '| 국면 | 300세대 미만 RMSE | 1000세대 이상 RMSE | 비율 |','|---|---:|---:|---:|']
    z = f[(f.dimension=='households') & (f.model=='inner_selected') & f.table.str.endswith('_window')]
    for key,g in z.groupby('table'):
        p = g.set_index('group').RMSE
        if '<300' in p and '>=1000' in p and p['>=1000'] > 0:
            lines.append(f'| {key} | {p["<300"]:.3f} | {p[">=1000"]:.3f} | {p["<300"]/p[">=1000"]:.3f} |')
    lines += ['', '## MLP 비교', '고정 은닉층 64·32, ReLU, Adam, 최대 300회. 외부 fold로 튜닝하지 않으며 행 단위 early stopping을 사용하지 않는다.', '',
              '| 표 | 모델 | RMSE | R² | 순위상관 | 학습 가중치 |','|---|---|---:|---:|---:|---|']
    for r in m.itertuples(index=False):
        lines.append(f'| {r.table} | {r.model} | {r.RMSE:.3f} | {r.R2:.3f} | {r.Spearman:.3f} | {r.weighted_fit} |')
    (OUT/'hyperparam/summary.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('Supplementary output validation passed.')


if __name__ == '__main__':
    run()
