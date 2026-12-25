"""Train a demonstration model on reproducible synthetic data.
Replace this generated data with a real, permissioned student dataset for research use.
"""
import os
import numpy as np
import joblib
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE_DIR, 'student_score_model.joblib')


def train_and_save():
    rng = np.random.default_rng(42)
    n = 1800
    hours = rng.uniform(0, 10, n)
    attendance = rng.uniform(35, 100, n)
    previous = rng.uniform(20, 100, n)
    tutoring = rng.integers(0, 9, n)
    noise = rng.normal(0, 7, n)
    target = np.clip(12 + hours * 2.4 + attendance * 0.22 + previous * 0.34 + tutoring * 0.9 + noise, 0, 100)
    X = np.column_stack([hours, attendance, previous, tutoring])
    X_train, X_test, y_train, y_test = train_test_split(X, target, test_size=0.2, random_state=42)
    model = RandomForestRegressor(n_estimators=180, max_depth=12, min_samples_leaf=2, random_state=42)
    model.fit(X_train, y_train)
    predictions = model.predict(X_test)
    print(f'MAE: {mean_absolute_error(y_test, predictions):.2f}')
    print(f'RMSE: {np.sqrt(mean_squared_error(y_test, predictions)):.2f}')
    print(f'R2: {r2_score(y_test, predictions):.3f}')
    joblib.dump(model, MODEL_PATH)
    print(f'Model saved: {MODEL_PATH}')
    return model


if __name__ == '__main__':
    train_and_save()
