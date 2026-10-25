"""Command modules of ``experiments/eval_rag.py`` (Phase 17, D-11 subcommand registry).

Every module here that does not start with an underscore is discovered by the dispatcher (``pkgutil.iter_modules``) and
must expose ``register(subparsers)``. Later plans add a command by adding a module; the dispatcher is never edited.
Top-level imports stay on the standard library and :mod:`eval_rag_cmds._common`; heavy imports happen inside handlers.
"""
