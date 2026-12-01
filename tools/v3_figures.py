"""README용 그림 3개: 서울 지수와 국면, 국면별 설명력, 특성 효과. 입력은 저장소 파일과 reports/v3/*.csv."""
import pathlib
import numpy as np, pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT/'reports/v3/figures'; OUT.mkdir(parents=True, exist_ok=True)
for name in ['Noto Sans CJK KR', 'NanumGothic', 'Malgun Gothic', 'AppleGothic']:
    if any(name in f.name for f in font_manager.fontManager.ttflist):
        plt.rcParams['font.family'] = name; break
plt.rcParams.update({'axes.unicode_minus': False, 'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.edgecolor': '#bdbdbd', 'axes.labelcolor': '#191919', 'xtick.color': '#666666',
                     'ytick.color': '#666666', 'font.size': 10})
BLUE, RED, GRAY, TEXT, SUB = '#257de0', '#ec4647', '#9c9c9c', '#191919', '#666666'
REG = [('상승기 ①', '2017-01', '2018-10'), ('조정기', '2018-11', '2019-04'), ('상승기 ②', '2019-05', '2021-10'),
       ('하락기', '2021-11', '2023-01'), ('회복기', '2023-02', '2024-07'), ('상승기 ③', '2024-08', '2026-08')]
KEYS = ['up1', 'corr', 'up2', 'down', 'rec', 'up3']
NAMES = [r[0] for r in REG]

# 1. 공식 지수와 국면
d = pd.read_csv(ROOT/'data/external/rone_apt_trade_index_seoul_raw.csv', dtype={'ym': str})
d['t'] = pd.to_datetime(d.ym, format='%Y%m'); d = d[(d.t >= '2017-01-01')].dropna(subset=['서울'])
fig, ax = plt.subplots(figsize=(10, 3.6), dpi=200)
for i, (n, a, b) in enumerate(REG):
    lo, hi = pd.Timestamp(a), pd.Timestamp(b) + pd.offsets.MonthEnd(0)
    down = n in ('조정기', '하락기')
    ax.axvspan(lo, hi, color='#fde2e2' if down else ('#eef4fc' if i % 2 == 0 else '#f6f9fe'), lw=0)
    ax.text(lo + (hi - lo) / 2, 1.02, n, transform=ax.get_xaxis_transform(), ha='center', va='bottom',
            color=RED if down else SUB, fontsize=9)
ax.plot(d.t, d['서울'], color=BLUE, lw=2)
ax.set_ylabel('지수 (2026-06 = 100)', color=SUB); ax.grid(axis='y', color='#ececec', lw=0.8); ax.set_axisbelow(True)
ax.set_title('서울 아파트 실거래가격지수(한국부동산원)와 시장 국면', loc='left', color=TEXT, fontsize=12, pad=22)
fig.tight_layout(); fig.savefig(OUT/'fig1_regimes.png'); plt.close(fig)

# 2. 국면별 설명력 (바깥 fold R²), 창 방식
p = pd.read_csv(ROOT/'reports/v3/perf_bootstrap.csv').set_index('table')
fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), dpi=200, sharey=True)
for ax, m, title in zip(axes, ('window', 'slope'), ('창 방식 (주 분석)', '기울기 방식 (보조)')):
    rows = [f'{k}_{m}' for k in KEYS]; y = np.arange(len(rows))[::-1]
    b1, sel = p.loc[rows, 'R2_b1'].values, p.loc[rows, 'R2_inner_selected'].values
    ax.barh(y + 0.19, b1, height=0.34, color=GRAY, label='자치구 평균(b1)')
    ax.barh(y - 0.19, sel, height=0.34, color=BLUE, label='선택 모델(대부분 CatBoost)')
    for yy, v in zip(y - 0.19, sel): ax.text(v + 0.01, yy, f'{v:.2f}', va='center', color=TEXT, fontsize=8.5)
    for yy, v in zip(y + 0.19, b1): ax.text(max(v, 0) + 0.01, yy, f'{v:.2f}', va='center', color=SUB, fontsize=8)
    ax.set_yticks(y, NAMES); ax.set_xlim(0, 0.8); ax.set_title(title, loc='left', color=TEXT, fontsize=11)
    ax.grid(axis='x', color='#ececec', lw=0.8); ax.set_axisbelow(True); ax.set_xlabel('R² (처음 보는 동네)', color=SUB)
h, l = axes[0].get_legend_handles_labels()
fig.legend(h, l, loc='upper right', ncol=2, frameon=False, fontsize=9)
fig.suptitle('국면별 설명력: 위치(자치구)만 vs 아파트 특성까지', x=0.01, ha='left', color=TEXT, fontsize=12)
fig.tight_layout(rect=(0, 0, 1, 0.95)); fig.savefig(OUT/'fig2_performance.png'); plt.close(fig)

# 3. 특성 효과 (Ridge 표준화 계수, 창 방식), 인정된 효과는 굵은 테두리
e = pd.read_csv(ROOT/'reports/v3/effects_baseline.csv'); e = e[e.method == 'window']
order = ['연식_개월_a', '세대수', '단지명_상위10브랜드', '1km내_노선수', '최근접_역_거리', '전용면적', '1km내_학교수',
         '최근접_초등학교_거리', '세대당_주차대수', '시공사_상위10', '재건축연한', '층']
label = {'연식_개월_a': '연식(오래될수록)', '세대수': '세대수', '단지명_상위10브랜드': '상위10 브랜드 단지명', '1km내_노선수': '1km 내 노선 수',
         '최근접_역_거리': '최근접 역 거리', '전용면적': '전용면적', '1km내_학교수': '1km 내 학교 수', '최근접_초등학교_거리': '초등학교 거리',
         '세대당_주차대수': '세대당 주차', '시공사_상위10': '시공사 상위10', '재건축연한': '재건축 연한(30년)', '층': '층 (측정 착시, 해석 제외)'}
C = e.pivot_table(index='feature', columns='regime', values='ridge_coef').loc[order, KEYS]
S = e.pivot_table(index='feature', columns='regime', values='effect').loc[order, KEYS]
lim = 5
fig, ax = plt.subplots(figsize=(8.6, 5.6), dpi=200)
cmap = matplotlib.colors.LinearSegmentedColormap.from_list('div', [RED, '#efefef', BLUE])
ax.imshow(C.clip(-lim, lim).values, cmap=cmap, vmin=-lim, vmax=lim, aspect='auto')
for i in range(len(order)):
    for j in range(len(KEYS)):
        v, s = C.iloc[i, j], S.iloc[i, j]
        ax.text(j, i, f'{v:+.1f}', ha='center', va='center', fontsize=9,
                color=TEXT, fontweight='bold' if s != 0 else 'normal')
        if s != 0:
            ax.add_patch(plt.Rectangle((j - .5, i - .5), 1, 1, fill=False, ec=TEXT, lw=1.6))
ax.set_xticks(range(len(KEYS)), NAMES); ax.set_yticks(range(len(order)), [label[o] for o in order])
ax.tick_params(length=0); [s.set_visible(False) for s in ax.spines.values()]
ax.set_title('특성 1 표준편차당 서울 대비 상대 변화(%p), 창 방식\n테두리 = Ridge 95% 구간이 0 제외 + CatBoost SHAP 방향 일치',
             loc='left', color=TEXT, fontsize=11)
ax.text(0, -0.13, '파랑 = 서울보다 더 오름/덜 떨어짐, 빨강 = 덜 오름/더 떨어짐. 색은 ±5에서 잘림.', transform=ax.transAxes, color=SUB, fontsize=8.5)
fig.tight_layout(); fig.savefig(OUT/'fig3_effects.png'); plt.close(fig)
print('saved', sorted(p.name for p in OUT.glob('*.png')))
