"""Load a valid scikit-learn model and predict a student's expected exam score."""
import os
import joblib
import numpy as np

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE_DIR, 'student_score_model.joblib')


def _is_predictive_model(candidate):
    """A joblib file must contain an estimator, not a metadata/config dictionary."""
    return callable(getattr(candidate, 'predict', None))


def _load_or_train():
    if os.path.exists(MODEL_PATH):
        try:
            candidate = joblib.load(MODEL_PATH)
            if _is_predictive_model(candidate):
                return candidate
            # Older/bad builds may have saved metadata as a dict instead of the estimator.
            print('Invalid ML artifact found (no predict method). Rebuilding model...')
        except Exception as exc:
            print(f'Could not load existing ML model ({exc}). Rebuilding model...')
        try:
            os.remove(MODEL_PATH)
        except OSError as exc:
            raise RuntimeError(
                f'Cannot replace invalid model file at {MODEL_PATH}: {exc}. '
                'Close other app instances and check file permissions.'
            ) from exc

    from .train_model import train_and_save
    model = train_and_save()
    if not _is_predictive_model(model):
        raise TypeError('Model training did not return a scikit-learn estimator with predict().')
    return model


def predict_score(hours_studied, attendance, previous_scores, tutoring_sessions):
    values = [float(hours_studied), float(attendance), float(previous_scores), int(tutoring_sessions)]
    if not (0 <= values[0] <= 24 and 0 <= values[1] <= 100 and 0 <= values[2] <= 100 and 0 <= values[3] <= 50):
        raise ValueError('Input values are outside the accepted ranges.')
    model = _load_or_train()
    features = np.array([values], dtype=float)
    prediction = float(model.predict(features)[0])
    return round(max(0.0, min(100.0, prediction)), 1)
