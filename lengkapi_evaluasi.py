"""Jalankan dari folder utama repositori: python lengkapi_evaluasi.py
Butuh datasets/interim/2026/features_dataset.parquet. Hasil: out/lengkapi_evaluasi.txt"""
import numpy as np, pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import Lasso
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler, FunctionTransformer
from sklearn.svm import SVC

df = pd.read_parquet('datasets/interim/2026/features_dataset.parquet').sort_values(['hour', 'zone_id'])
LAG = ['lag_1', 'lag_24', 'lag_168', 'roll_24', 'roll_168']
NUM = ['hour_of_day', 'day_of_week', 'month', 'is_weekend', 'is_holiday', 'is_major_nyc_event',
       'PU_longitude', 'PU_latitude', 'is_airport', 'is_cbd'] + LAG
T = 'target_pickup_count'
tr, va, te = (df[df.split == s].copy() for s in ('train', 'validation', 'test'))
out = []
def log(*a):
    s = ' '.join(str(x) for x in a); print(s); out.append(s)

def lasso(log1p=False):
    steps = [('num', StandardScaler(), NUM), ('cat', OneHotEncoder(handle_unknown='ignore'), ['PU_borough'])]
    if log1p:  # fitur riwayat dan target sama-sama ditransformasi
        other = [c for c in NUM if c not in LAG]
        steps = [('lag', Pipeline([('log', FunctionTransformer(np.log1p)), ('sc', StandardScaler())]), LAG),
                 ('num', StandardScaler(), other), steps[1]]
    m = Pipeline([('pre', ColumnTransformer(steps, sparse_threshold=0)),
                  ('m', Lasso(alpha=0.001 if log1p else 0.1, max_iter=2500, tol=1e-3))])
    m.fit(tr[NUM + ['PU_borough']], np.log1p(tr[T]) if log1p else tr[T])
    def pred(d):
        p = m.predict(d[NUM + ['PU_borough']])
        return np.maximum(np.expm1(p) if log1p else p, 0)
    return pred

plain, logged = lasso(), lasso(True)
log('Lasso log1p (diperbaiki) MAE Mei:', np.abs(logged(va) - va[T]).mean(), '| Lasso asli:', np.abs(plain(va) - va[T]).mean())

# SVM akhir: 5.000 contoh per kelas
s = pd.concat([g.sample(min(len(g), 5000), random_state=42) for _, g in tr.groupby('demand_level', observed=True)])
svm = Pipeline([('sc', StandardScaler()), ('m', SVC(C=10, gamma=0.01, class_weight='balanced'))])
svm.fit(s[NUM], s['demand_level'].astype(str))

total = tr.groupby('zone_id')[T].sum()
top20 = total.nlargest(20).index
te['lasso'] = plain(te)
g = te[te.zone_id.isin(top20)]
for n in ('lasso', 'lag_168'):
    log('Juni WAPE 20 zona utama', n, 100 * np.abs(g[n] - g[T]).sum() / g[T].sum())

rank = pd.Series(svm.predict(te[NUM]), index=te.index).map({'Rendah': 0, 'Sedang': 1, 'Tinggi': 2})
te['svm'] = rank * 1e6 + te['lag_1']
te['statis'] = te.zone_id.map(total)
for k in (10, 20, 50):
    for n in ('statis', 'lag_1', 'lag_168', 'lasso', 'svm', T):
        top = te.sort_values(['hour', n], ascending=[True, False], kind='stable').groupby('hour').head(k)
        log(f'Juni cakupan K={k}', 'oracle' if n == T else n, 100 * top[T].sum() / te[T].sum())

city = df.groupby('hour')[T].sum()
y = city[city.index >= '2026-06-01']
p = city.shift(168, freq='h').reindex(y.index)
e = y - p
log('Juni total kota, prediksi mingguan: MAE', e.abs().mean(), 'RMSE', np.sqrt((e ** 2).mean()),
    'WAPE', 100 * e.abs().sum() / y.sum())
open('out/lengkapi_evaluasi.txt', 'w').write('\n'.join(out))
