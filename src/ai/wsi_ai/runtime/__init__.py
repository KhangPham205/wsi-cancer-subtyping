"""CPU/CUDA device and precision policy.

Modules: ``device``, ``paths``, ``filelock``, ``gpu_lease`` (torch-free GPU arbitration)
and ``gpu_session`` (the lease -> unload -> headroom -> CUDA init order).
"""
