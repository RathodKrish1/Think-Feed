# app/papers/docs_recommender_singleton.py
import threading

_doc_recommender = None
_lock = threading.Lock()


def get_doc_recommender():
    """
    Return a singleton DocLoopRecommender instance.
    Thread-safe: uses a lock so only one thread loads the model.
    """
    global _doc_recommender
    if _doc_recommender is not None:
        return _doc_recommender

    with _lock:
        if _doc_recommender is not None:
            return _doc_recommender

        import importlib.util
        from django.conf import settings

        model_dir = str(settings.BASE_DIR.parent / "models")
        spec = importlib.util.spec_from_file_location(
            "docs_recommender",
            str(settings.BASE_DIR.parent / "models" / "docs_recommender.py")
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _doc_recommender = module.DocLoopRecommender(model_dir)

    return _doc_recommender
