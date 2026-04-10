import numpy as np

class SimpleAnomalyDetector:

    def detect_temperature(self, values):
        if len(values) < 5:
            return False

        mean = np.mean(values)
        std = np.std(values)

        last = values[-1]

        # anomalie si trop loin de la moyenne
        if abs(last - mean) > 2 * std:
            return True

        return False