"""Hilbert-ordered bidirectional Mamba mixer (Phase 20B-02/03).

Synthetic bags only. The reference scan is a Python loop: keep N small.
"""

from __future__ import annotations

import numpy as np
import pytest
import torch

from wsi_ai.models.coords import CoordinateGridError, MissingCoordinatesError
from wsi_ai.models.mixers.mamba import (
    MambaMixer,
    MambaMixerConfig,
    kernel_selective_scan,
    selective_scan_ref,
)

try:
    import mamba_ssm  # noqa: F401

    HAS_MAMBA_SSM = True
except ImportError:
    HAS_MAMBA_SSM = False

HAS_CUDA = torch.cuda.is_available()

# Pre-registered M1 parameter counts (19-S3 draft; K-03a measured the two blocks).
M1_BI_PARAMS = 876032
M1_UNI_PARAMS = 438272
M1_PE_PARAMS = 884480
M1_TWO_BLOCKS_PARAMS = 875520


def _cells(n: int, seed: int, side: int = 16) -> torch.Tensor:
    rng = np.random.default_rng(seed)
    take = rng.choice(side * side, size=n, replace=False)
    return torch.from_numpy(np.stack([take // side, take % side], axis=1).astype(np.int64))


def _count(module: torch.nn.Module) -> int:
    return sum(p.numel() for p in module.parameters())


def test_m1_parameter_counts():
    assert _count(MambaMixer(MambaMixerConfig(d_model=256))) == M1_BI_PARAMS
    assert _count(MambaMixer(MambaMixerConfig(d_model=256, direction="uni"))) == M1_UNI_PARAMS
    assert _count(MambaMixer(MambaMixerConfig(d_model=256, positional_encoding=True))) == M1_PE_PARAMS
    bi = MambaMixer(MambaMixerConfig(d_model=256))
    assert _count(bi.forward_block) + _count(bi.backward_block) == M1_TWO_BLOCKS_PARAMS


def test_permutation_equivariance():
    torch.manual_seed(0)
    mixer = MambaMixer(MambaMixerConfig(d_model=32)).eval()
    torch.manual_seed(1)
    tokens = torch.randn(24, 32)
    coords = _cells(24, seed=5)
    perm = torch.randperm(24)
    with torch.no_grad():
        out = mixer(tokens, coords)
        out_perm = mixer(tokens[perm], coords[perm])
    assert torch.allclose(out_perm, out[perm], atol=1e-6)


def test_deterministic_with_fixed_seed():
    tokens = torch.randn(16, 32, generator=torch.Generator().manual_seed(9))
    coords = _cells(16, seed=9)
    torch.manual_seed(4)
    first = MambaMixer(MambaMixerConfig(d_model=32)).eval()
    torch.manual_seed(4)
    second = MambaMixer(MambaMixerConfig(d_model=32)).eval()
    with torch.no_grad():
        assert torch.equal(first(tokens, coords), second(tokens, coords))


def test_missing_coords_raises():
    mixer = MambaMixer(MambaMixerConfig(d_model=16)).eval()
    with pytest.raises(MissingCoordinatesError):
        mixer(torch.randn(8, 16), None)


def test_coords_shape_errors():
    mixer = MambaMixer(MambaMixerConfig(d_model=16)).eval()
    tokens = torch.randn(8, 16)
    with pytest.raises(CoordinateGridError):
        mixer(tokens, torch.zeros(8, 3, dtype=torch.int64))  # not [N, 2]
    with pytest.raises(CoordinateGridError):
        mixer(tokens, torch.zeros(7, 2, dtype=torch.int64))  # row-count mismatch


def test_selective_scan_ref_matches_naive_loop():
    """The vectorised reference equals a per-step loop written independently here."""
    torch.manual_seed(2)
    b, d, L, n = 2, 8, 5, 4
    u = torch.randn(b, d, L)
    delta = torch.randn(b, d, L)
    A = -torch.rand(d, n) - 0.5
    B = torch.randn(b, n, L)
    C = torch.randn(b, n, L)
    D = torch.randn(d)
    z = torch.randn(b, d, L)
    bias = torch.randn(d)
    got = selective_scan_ref(u, delta, A, B, C, D, z, bias)
    # Naive loop over the sequence.
    dt = torch.nn.functional.softplus(delta.float() + bias.float()[None, :, None])
    state = torch.zeros(b, d, n)
    ys = []
    for t in range(L):
        state = torch.exp(dt[:, :, t, None] * A[None]) * state + (
            dt[:, :, t, None] * B[:, :, t][:, None, :] * u[:, :, t][:, :, None]
        )
        ys.append(torch.einsum("bdn,bn->bd", state, C[:, :, t]))
    y = torch.stack(ys, dim=2)
    want = (y + u.float() * D.float()[None, :, None]) * torch.nn.functional.silu(z.float())
    assert torch.allclose(got.float(), want, atol=1e-5)


def test_reference_backend_reported_without_kernel():
    if HAS_MAMBA_SSM:
        pytest.skip("mamba_ssm is installed; the no-kernel path is covered on hosts without it")
    assert kernel_selective_scan() is None
    mixer = MambaMixer(MambaMixerConfig(d_model=16)).eval()
    with torch.no_grad():
        mixer(torch.randn(10, 16), _cells(10, seed=0))
    assert mixer.last_backend == "reference"


def test_kernel_matches_reference_when_available():
    if not (HAS_MAMBA_SSM and HAS_CUDA):
        pytest.skip("mamba_ssm not installed (no nvcc on this host); runs on Kaggle")
    torch.manual_seed(6)
    ref = MambaMixer(MambaMixerConfig(d_model=32, scan_backend="reference")).eval().cuda()
    torch.manual_seed(6)
    kern = MambaMixer(MambaMixerConfig(d_model=32, scan_backend="kernel")).eval().cuda()
    tokens = torch.randn(24, 32, device="cuda")
    coords = _cells(24, seed=6)
    with torch.no_grad():
        assert torch.allclose(kern(tokens, coords), ref(tokens, coords), atol=2e-3)


def test_uni_vs_bi_differ():
    torch.manual_seed(0)
    uni = MambaMixer(MambaMixerConfig(d_model=32, direction="uni")).eval()
    torch.manual_seed(0)
    bi = MambaMixer(MambaMixerConfig(d_model=32, direction="bi")).eval()
    tokens = torch.randn(16, 32)
    coords = _cells(16, seed=1)
    with torch.no_grad():
        assert not torch.allclose(uni(tokens, coords), bi(tokens, coords), atol=1e-6)


def test_pe_changes_output_only_when_enabled():
    torch.manual_seed(0)
    plain = MambaMixer(MambaMixerConfig(d_model=32)).eval()
    torch.manual_seed(0)
    other_bands = MambaMixer(MambaMixerConfig(d_model=32, pe_bands=4)).eval()
    torch.manual_seed(0)
    pe = MambaMixer(MambaMixerConfig(d_model=32, positional_encoding=True)).eval()
    tokens = torch.randn(16, 32)
    coords = _cells(16, seed=2)
    with torch.no_grad():
        base, same, changed = plain(tokens, coords), other_bands(tokens, coords), pe(tokens, coords)
    assert torch.equal(base, same)  # pe_bands is inert without positional_encoding
    assert not torch.allclose(base, changed, atol=1e-6)


def test_gradient_flows_to_all_parameters():
    torch.manual_seed(0)
    mixer = MambaMixer(MambaMixerConfig(d_model=32)).train()
    out = mixer(torch.randn(12, 32), _cells(12, seed=3))
    mixer.zero_grad(set_to_none=True)
    out.sum().backward()
    missing = [name for name, p in mixer.named_parameters() if p.grad is None]
    assert not missing, f"no gradient on {missing}"
