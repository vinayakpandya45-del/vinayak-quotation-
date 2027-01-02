
import cv2
import numpy as np
from pathlib import Path
from functools import lru_cache


# =====================================
# VINAYAK PHOTOGRAPHY - FACE ENGINE
# =====================================

BASE_DIR = Path(__file__).resolve().parent
MODEL_DIR = BASE_DIR / "models"

YUNET_MODEL = MODEL_DIR / "face_detection_yunet_2023mar.onnx"
SFACE_MODEL = MODEL_DIR / "face_recognition_sface_2021dec_int8.onnx"


@lru_cache(maxsize=1)
def load_face_models():
    """Load face detection and recognition models once."""

    if not YUNET_MODEL.exists():
        raise FileNotFoundError(
            f"YuNet model not found: {YUNET_MODEL}"
        )

    if not SFACE_MODEL.exists():
        raise FileNotFoundError(
            f"SFace model not found: {SFACE_MODEL}"
        )

    detector = cv2.FaceDetectorYN.create(
        str(YUNET_MODEL),
        "",
        (320, 320),
        0.7,
        0.3,
        5000
    )

    recognizer = cv2.FaceRecognizerSF.create(
        str(SFACE_MODEL),
        ""
    )

    return detector, recognizer


def image_from_bytes(image_bytes):
    """Convert uploaded image bytes into OpenCV image."""

    if not image_bytes:
        return None

    try:
        array = np.frombuffer(image_bytes, dtype=np.uint8)
        image = cv2.imdecode(array, cv2.IMREAD_COLOR)

        if image is None:
            return None

        return image

    except Exception:
        return None


def extract_face_embeddings(image_bytes, max_faces=20):
    """
    Extract normalized face embeddings from an image.

    Returns:
        List of face embeddings.
    """

    image = image_from_bytes(image_bytes)

    if image is None:
        return []

    height, width = image.shape[:2]

    if width < 50 or height < 50:
        return []

    detector, recognizer = load_face_models()

    detector.setInputSize((width, height))

    _, faces = detector.detect(image)

    if faces is None or len(faces) == 0:
        return []

    # Process clearer/larger faces first.
    faces = sorted(
        faces,
        key=lambda face: float(face[2] * face[3]),
        reverse=True
    )

    embeddings = []

    for face in faces[:max_faces]:
        try:
            aligned = recognizer.alignCrop(image, face)

            feature = recognizer.feature(aligned)

            feature = np.asarray(
                feature,
                dtype=np.float32
            ).flatten()

            norm = np.linalg.norm(feature)

            if norm <= 0:
                continue

            feature = feature / norm

            embeddings.append(
                feature.astype(float).tolist()
            )

        except Exception:
            continue

    return embeddings


def compare_faces(embedding1, embedding2):
    """Calculate cosine similarity between two embeddings."""

    try:
        a = np.asarray(embedding1, dtype=np.float32).flatten()
        b = np.asarray(embedding2, dtype=np.float32).flatten()

        if a.size != b.size or a.size == 0:
            return 0.0

        norm_a = np.linalg.norm(a)
        norm_b = np.linalg.norm(b)

        if norm_a <= 0 or norm_b <= 0:
            return 0.0

        return float(
            np.dot(a, b) / (norm_a * norm_b)
        )

    except Exception:
        return 0.0


def find_matching_embeddings(
    search_embedding,
    stored_embeddings,
    threshold=0.363
):
    """
    Compare one customer face against stored event embeddings.

    stored_embeddings format:
    [
        {
            "photo_id": "photo123",
            "embedding": [...]
        }
    ]

    Returns matching photo IDs and similarity scores.
    """

    matches = []

    for item in stored_embeddings:
        try:
            score = compare_faces(
                search_embedding,
                item["embedding"]
            )

            if score >= threshold:
                matches.append({
                    "photo_id": item["photo_id"],
                    "score": score
                })

        except Exception:
            continue

    matches.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    return matches

