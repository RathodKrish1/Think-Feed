# app/papers/recommender_singleton.py
# Loads the recommender ONCE and reuses it across all requests.
# This avoids re-reading ~2.5 GB of model files from disk on every feed request.

import threading

_recommender = None
_lock = threading.Lock()


def get_recommender():
    """
    Return a singleton ThinkFeedRecommender instance.
    Thread-safe: uses a lock so only one thread loads the model.
    """
    global _recommender
    if _recommender is not None:
        return _recommender

    with _lock:
        # Double-check after acquiring lock
        if _recommender is not None:
            return _recommender

        import importlib.util
        from django.conf import settings

        model_dir = str(settings.BASE_DIR.parent / "models")
        spec = importlib.util.spec_from_file_location(
            "recommender",
            str(settings.BASE_DIR.parent / "models" / "recommender.py")
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _recommender = module.ThinkFeedRecommender(model_dir)

    return _recommender
