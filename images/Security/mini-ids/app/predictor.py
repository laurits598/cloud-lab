"""Loads the ONNX model and turns feature dicts into a malicious probability."""

import warnings

import joblib
import numpy as np
import onnxruntime as ort


class Predictor:
    def __init__(self, model_path, scaler_path, features_path):
        self.feature_names = joblib.load(features_path)  # exact order the model expects
        self.scaler = joblib.load(scaler_path)
        self.session = ort.InferenceSession(model_path, providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name

        # The scaler was fitted on a DataFrame; we pass plain arrays. Silence the name warning.
        warnings.filterwarnings("ignore", message="X does not have valid feature names")

    def predict(self, sample):
        """sample: feature dict -> malicious probability (0..1)."""
        missing = [name for name in self.feature_names if name not in sample]
        if missing:
            raise ValueError(f"Missing model features: {missing}")
        x = np.array([[sample[name] for name in self.feature_names]], dtype=np.float32)
        x = self.scaler.transform(x).astype(np.float32)
        logit = self.session.run(None, {self.input_name: x})[0]
        return float(_sigmoid(logit[0][0]))


def _sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))
