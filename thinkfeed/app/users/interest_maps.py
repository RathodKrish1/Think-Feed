# app/users/interest_maps.py

# ── Paper / arXiv categories actually in the DB ──────────────────────────────
# Maps the human-readable category name → arXiv prefix(es) used in all_categories
PAPER_CATEGORY_MAP = {
    "Astrophysics"          : ["astro-ph"],
    "Computer Science"      : ["cs"],
    "Condensed Matter"      : ["cond-mat"],
    "Economics"             : ["econ"],
    "Electrical Engineering": ["eess"],
    "General Relativity"    : ["gr-qc"],
    "High Energy Physics"   : ["hep-ex", "hep-lat", "hep-ph", "hep-th"],
    "Mathematics"           : ["math"],
    "Nonlinear Sciences"    : ["nlin"],
    "Other"                 : ["physics.gen-ph", "q-fin"],
    "Physics"               : ["physics"],
    "Quantitative Biology"  : ["q-bio"],
    "Quantitative Finance"  : ["q-fin"],
    "Statistics"            : ["stat"],
}

# ── Programming languages in the docs DB ─────────────────────────────────────
LANGUAGE_MAP = {
    "Go"     : ["cs.PL", "cs.DC"],
    "Julia"  : ["cs.MS", "math.NA"],
    "JS"     : ["cs.PL", "cs.SE"],
    "Python" : ["cs.PL", "cs.LG", "stat.CO"],
    "Rust"   : ["cs.PL", "cs.SE"],
}

# ── Libraries / tools in the docs DB ─────────────────────────────────────────
LIBRARY_MAP = {
    "Airflow"          : ["cs.DC"],
    "Ansible"          : ["cs.DC", "cs.SE"],
    "CatBoost"         : ["cs.LG", "stat.ML"],
    "Celery"           : ["cs.DC"],
    "dbt"              : ["cs.DB"],
    "Flask"            : ["cs.SE"],
    "Gensim"           : ["cs.CL"],
    "GraphQL"          : ["cs.SE"],
    "gRPC"             : ["cs.NI", "cs.SE"],
    "JAX"              : ["cs.LG", "cs.MS"],
    "Lightning"        : ["cs.LG"],
    "Matplotlib"       : ["cs.MS"],
    "NLTK"             : ["cs.CL"],
    "NumPy"            : ["cs.MS", "stat.CO"],
    "Optuna"           : ["cs.LG"],
    "Pandas"           : ["cs.MS", "stat.CO"],
    "Plotly"           : ["cs.MS"],
    "Prefect"          : ["cs.DC"],
    "Pydantic"         : ["cs.SE"],
    "Seaborn"          : ["cs.MS"],
    "spaCy"            : ["cs.CL"],
    "SQLAlchemy"       : ["cs.DB"],
    "Stable Diffusion" : ["cs.CV", "cs.LG"],
    "Terraform"        : ["cs.DC"],
    "TypeScript"       : ["cs.PL", "cs.SE"],
    "Vite"             : ["cs.SE"],
    "Webpack"          : ["cs.SE"],
    "XGBoost"          : ["cs.LG", "stat.ML"],
}

# ── Frameworks in the docs DB ─────────────────────────────────────────────────
FRAMEWORK_MAP = {
    "Django"       : ["cs.SE"],
    "FastAPI"      : ["cs.SE", "cs.NI"],
    "Hugging Face" : ["cs.CL", "cs.LG"],
    "Keras"        : ["cs.LG", "cs.NE"],
    "LangChain"    : ["cs.CL", "cs.AI"],
    "MDN / Web"    : ["cs.SE", "cs.HC"],
    "React"        : ["cs.HC", "cs.SE"],
    "Scikit-learn" : ["cs.LG", "stat.ML"],
    "TensorFlow"   : ["cs.LG", "cs.NE"],
}

# ── DevOps tools in the docs DB ───────────────────────────────────────────────
DEVOPS_MAP = {
    "Docker"    : ["cs.DC", "cs.SE"],
    "Kubernetes": ["cs.DC", "cs.NI"],
}

# ── Legacy maps kept for backward compat (used by old sessions / profiles) ────
TECH_DOMAIN_MAP = {}
NONTECH_DOMAIN_MAP = {}
NONTECH_SECTIONS = {}


def get_arxiv_categories(user_type=None, languages=None, frameworks=None,
                          tech_domains=None, nontech_domains=None,
                          paper_categories=None, libraries=None, devops=None):
    """
    Accumulate arXiv category prefixes from all selection buckets.
    All arguments are lists of human-readable names as presented in the UI.
    """
    cats = set()

    for item in (paper_categories or []):
        cats.update(PAPER_CATEGORY_MAP.get(item, []))

    for item in (languages or []):
        cats.update(LANGUAGE_MAP.get(item, []))

    for item in (libraries or []):
        cats.update(LIBRARY_MAP.get(item, []))

    for item in (frameworks or []):
        cats.update(FRAMEWORK_MAP.get(item, []))

    for item in (devops or []):
        cats.update(DEVOPS_MAP.get(item, []))

    # Legacy support (old profiles that still have tech_domains / nontech_domains)
    for item in (tech_domains or []):
        pass  # no mapping needed; kept so old profiles don't crash
    for item in (nontech_domains or []):
        pass

    return list(cats)