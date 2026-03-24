import librosa
import numpy as np
import tensorflow as tf
import xgboost as xgb

class CallAnalyzer:
    def __init__(self, config, yamnet_model, xgb_model):
        self.config = config
        self.yamnet_model = yamnet_model
        self.xgb_model = xgb_model

    def extract_features_from_array(self, y_stereo):
        try:
            if y_stereo.ndim == 1:
                y_stereo = np.stack([y_stereo, y_stereo])

            rms_l = np.sqrt(np.mean(y_stereo[0]**2) + 1e-9)
            rms_r = np.sqrt(np.mean(y_stereo[1]**2) + 1e-9)
            rms_total = np.sqrt(np.mean(y_stereo**2) + 1e-9)

            if rms_total < 0.0005:
                return "silence", None
            if (rms_l < 0.0001 and rms_r > 0.005) or (rms_r < 0.0001 and rms_l > 0.005):
                return "missing_side", None

            y_mono = librosa.to_mono(y_stereo)
            scores, embeddings, _ = self.yamnet_model(y_mono)
            mean_scores = tf.reduce_mean(scores, axis=0)
            top_class = tf.argmax(mean_scores).numpy()

            if top_class in [521, 522]:  # Dial tone / Ringing
                return "dial_tone", None

            embedding_vector = tf.reduce_mean(embeddings, axis=0).numpy()
            zcr = np.mean(librosa.feature.zero_crossing_rate(y_mono))
            spec_cent = np.mean(librosa.feature.spectral_centroid(y=y_mono, sr=self.config.SR)) / 5000
            balance = np.clip(rms_l / (rms_r + 1e-9), 0, 10)

            features = np.concatenate([embedding_vector, [balance, zcr, spec_cent]])
            return "needs_ai", features
        except Exception as e:
            print(f"❌ Error in extract_features: {e}")
            return "error", None

    def analyze_file(self, file_path):
        try:
            y_full, sr = librosa.load(file_path, sr=self.config.SR, mono=False)
            duration = librosa.get_duration(y=y_full, sr=sr)

            window_samples = self.config.DURATION * sr
            segment_probs = []
            segment_statuses = []

            if y_full.ndim == 1:
                n_samples = len(y_full)
                for start_sample in range(0, n_samples, window_samples):
                    end_sample = min(start_sample + window_samples, n_samples)
                    y_segment = y_full[start_sample:end_sample]
                    if len(y_segment) < window_samples // 2:
                        continue
                    status, feat = self.extract_features_from_array(y_segment)
                    segment_statuses.append(status)
                    if status == "needs_ai" and feat is not None:
                        dmatrix = xgb.DMatrix(feat.reshape(1, -1))
                        prob = self.xgb_model.predict(dmatrix)[0]
                    elif status in ["silence", "missing_side"]:
                        prob = 1.0
                    elif status == "dial_tone":
                        prob = 0.0
                    else:
                        prob = 0.5
                    segment_probs.append(float(prob))
            else:
                n_samples = y_full.shape[1]
                for start_sample in range(0, n_samples, window_samples):
                    end_sample = min(start_sample + window_samples, n_samples)
                    y_segment = y_full[:, start_sample:end_sample]
                    if y_segment.shape[1] < window_samples // 2:
                        continue
                    status, feat = self.extract_features_from_array(y_segment)
                    segment_statuses.append(status)
                    if status == "needs_ai" and feat is not None:
                        prob = self.xgb_model.predict(feat.reshape(1, -1))[0]
                    elif status in ["silence", "missing_side"]:
                        prob = 1.0
                    elif status == "dial_tone":
                        prob = 0.0
                    else:
                        prob = 0.5
                    segment_probs.append(float(prob))

            if not segment_probs:
                return {
                    "result": "GOOD",
                    "confidence": 0.0,
                    "duration": duration,
                    "segments": [],
                    "rule": "none",
                    "max_prob": 0.0,
                    "quality_score": 1.0
                }

            max_prob = np.max(segment_probs)
            avg_prob = np.mean(segment_probs)
            quality_score = 1 - avg_prob

            # Определяем итоговый результат
            if segment_statuses.count("dial_tone") >= (len(segment_statuses) / 2):
                final_result = "DIAL_TONE"
            else:
                final_result = "BAD" if (avg_prob > 0.5 or max_prob > 0.7) else "GOOD"

            # Определяем главное правило
            rule_priority = {"silence": 4, "missing_side": 3, "dial_tone": 2, "ai": 1, "unknown": 0}
            main_rule = max(segment_statuses, key=lambda r: rule_priority.get(r, 0)) if segment_statuses else "none"

            return {
                "result": final_result,
                "confidence": avg_prob,
                "duration": duration,
                "segments": segment_probs,
                "rule": main_rule,
                "max_prob": max_prob,
                "quality_score": quality_score
            }
        except Exception as e:
            print(f"❌ Error analyzing file {file_path}: {e}")
            return {
                "result": "ERROR",
                "confidence": 0.0,
                "duration": 0.0,
                "segments": [],
                "rule": "error",
                "max_prob": 0.0,
                "quality_score": 0.0
            }