"""Unit tests for patch extraction and grid generation."""

from __future__ import annotations

import numpy as np
import pytest

from wsi_ai.imaging.coordinate_transform import ROI
from wsi_ai.imaging.patch_extraction import (
    BoundaryPolicy,
    ExtractionResolutionMode,
    MppOutOfToleranceError,
    PatchCountLimitError,
    PatchExtractionConfig,
    compute_level0_footprint,
    compute_stride,
    resolve_level0_footprint,
    select_native_level,
)
from wsi_ai.imaging.patch_sampling import (
    PatchGridConfig,
    generate_patch_grid,
    compute_tissue_fractions,
)
from wsi_ai.imaging.tissue_detection import (
    TissueDetectionConfig,
    TissueMaskResult,
    detect_tissue,
)


# --------------------------------------------------------------------------- #
# Footprint computation
# --------------------------------------------------------------------------- #
class TestFootprintTargetMpp:
    def test_basic_footprint(self):
        """256px output at 0.5 MPP target, slide at 0.25 MPP → 512px level-0 footprint."""
        config = PatchExtractionConfig(
            output_width=256,
            output_height=256,
            resolution_mode=ExtractionResolutionMode.TARGET_MPP,
            target_mpp_x=0.5,
            target_mpp_y=0.5,
        )
        fp_w, fp_h, nl, ds = compute_level0_footprint(config, 0.25, 0.25, [1.0, 2.0, 4.0])
        assert fp_w == 512
        assert fp_h == 512

    def test_anisotropic_mpp(self):
        """Different X/Y MPP → different X/Y footprints."""
        config = PatchExtractionConfig(
            output_width=256,
            output_height=256,
            resolution_mode=ExtractionResolutionMode.TARGET_MPP,
            target_mpp_x=0.5,
            target_mpp_y=1.0,
        )
        # slide_mpp_x=0.25, slide_mpp_y=0.5
        fp_w, fp_h, nl, ds = compute_level0_footprint(config, 0.25, 0.5, [1.0, 2.0, 4.0])
        assert fp_w == 512  # 256 * 0.5 / 0.25
        assert fp_h == 512  # 256 * 1.0 / 0.5

    def test_missing_mpp_raises(self):
        config = PatchExtractionConfig(
            resolution_mode=ExtractionResolutionMode.TARGET_MPP,
            target_mpp_x=0.5,
            target_mpp_y=0.5,
        )
        with pytest.raises(ValueError, match="MPP"):
            compute_level0_footprint(config, None, None, [1.0, 2.0])

    def test_no_upsampling_by_default(self):
        """Requesting finer-than-native resolution should raise."""
        config = PatchExtractionConfig(
            output_width=256,
            output_height=256,
            resolution_mode=ExtractionResolutionMode.TARGET_MPP,
            target_mpp_x=0.01,  # Very fine → effective downsample < 1.0
            target_mpp_y=0.01,
        )
        with pytest.raises(ValueError, match="finer"):
            compute_level0_footprint(config, 0.25, 0.25, [1.0, 2.0, 4.0])


class TestFootprintNativeLevel:
    def test_level0(self):
        config = PatchExtractionConfig(
            resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL,
            native_level=0,
        )
        fp_w, fp_h, nl, ds = compute_level0_footprint(config, None, None, [1.0, 2.0, 4.0])
        assert fp_w == 256 and fp_h == 256
        assert nl == 0 and ds == 1.0

    def test_level1(self):
        config = PatchExtractionConfig(
            resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL,
            native_level=1,
        )
        fp_w, fp_h, nl, ds = compute_level0_footprint(config, None, None, [1.0, 2.0, 4.0])
        assert fp_w == 512 and fp_h == 512
        assert nl == 1 and ds == 2.0

    def test_invalid_level(self):
        config = PatchExtractionConfig(
            resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL,
            native_level=5,
        )
        with pytest.raises(ValueError, match="out of range"):
            compute_level0_footprint(config, None, None, [1.0, 2.0, 4.0])


class TestSelectNativeLevel:
    def test_selects_coarsest_acceptable(self):
        # effective ds=3.0, levels [1,2,4] → level 1 (ds=2.0)
        nl, ds = select_native_level(3.0, [1.0, 2.0, 4.0])
        assert nl == 1 and ds == 2.0

    def test_exact_match(self):
        nl, ds = select_native_level(4.0, [1.0, 2.0, 4.0])
        assert nl == 2 and ds == 4.0

    def test_finer_than_level0(self):
        with pytest.raises(ValueError):
            select_native_level(0.5, [1.0, 2.0, 4.0])


# --------------------------------------------------------------------------- #
# Stride
# --------------------------------------------------------------------------- #
class TestStride:
    def test_default_non_overlapping(self):
        config = PatchExtractionConfig()
        sx, sy = compute_stride(config, 256, 256)
        assert sx == 256 and sy == 256

    def test_custom_stride(self):
        config = PatchExtractionConfig(stride_x=128, stride_y=128)
        sx, sy = compute_stride(config, 256, 256)
        assert sx == 128 and sy == 128


# --------------------------------------------------------------------------- #
# Patch grid generation
# --------------------------------------------------------------------------- #
class TestPatchGrid:
    def _make_tissue_mask(self, slide_w=4096, slide_h=4096, mask_size=256):
        """Full-tissue mask (all pixels = tissue)."""
        mask = np.full((mask_size, mask_size), 255, dtype=np.uint8)
        return TissueMaskResult(
            mask=mask,
            mask_width=mask_size,
            mask_height=mask_size,
            level0_width=slide_w,
            level0_height=slide_h,
            tissue_fraction=1.0,
        )

    def test_full_slide_grid(self):
        config = PatchExtractionConfig(
            resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL,
            native_level=0,
        )
        grid_config = PatchGridConfig(extraction=config)
        tissue = self._make_tissue_mask()
        result = generate_patch_grid(
            grid_config, 4096, 4096, [1.0, 2.0, 4.0],
            tissue_mask=tissue,
        )
        # 4096/256 = 16 patches per axis → 256 total.
        assert result.patch_count == 256
        assert result.accepted_count == 256
        assert result.rejected_count == 0

    def test_roi_grid(self):
        config = PatchExtractionConfig(
            resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL,
            native_level=0,
        )
        roi = ROI(0, 0, 1024, 1024)
        grid_config = PatchGridConfig(extraction=config, roi=roi)
        tissue = self._make_tissue_mask()
        result = generate_patch_grid(
            grid_config, 4096, 4096, [1.0, 2.0, 4.0],
            tissue_mask=tissue,
        )
        # 1024/256 = 4 per axis → 16 patches.
        assert result.patch_count == 16

    def test_deterministic(self):
        config = PatchExtractionConfig(
            resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL,
            native_level=0,
        )
        grid_config = PatchGridConfig(extraction=config)
        tissue = self._make_tissue_mask()
        r1 = generate_patch_grid(grid_config, 4096, 4096, [1.0, 2.0, 4.0], tissue_mask=tissue)
        r2 = generate_patch_grid(grid_config, 4096, 4096, [1.0, 2.0, 4.0], tissue_mask=tissue)
        assert r1.patch_count == r2.patch_count
        for p1, p2 in zip(r1.patches, r2.patches):
            assert p1.x_level0 == p2.x_level0
            assert p1.y_level0 == p2.y_level0

    def test_tissue_filtering(self):
        """Mask with tissue only in one quadrant → patches in other quadrants rejected."""
        mask = np.zeros((256, 256), dtype=np.uint8)
        mask[:128, :128] = 255  # top-left quadrant = tissue
        tissue = TissueMaskResult(
            mask=mask, mask_width=256, mask_height=256,
            level0_width=4096, level0_height=4096, tissue_fraction=0.25,
        )
        config = PatchExtractionConfig(
            resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL,
            native_level=0,
            min_tissue_fraction=0.5,
        )
        grid_config = PatchGridConfig(extraction=config)
        result = generate_patch_grid(
            grid_config, 4096, 4096, [1.0, 2.0, 4.0], tissue_mask=tissue,
        )
        # Only patches in the top-left quadrant should be accepted.
        for patch in result.patches:
            assert patch.x_level0 < 2048 and patch.y_level0 < 2048

    def test_stride_overlap(self):
        config = PatchExtractionConfig(
            resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL,
            native_level=0,
            stride_x=128,
            stride_y=128,
        )
        grid_config = PatchGridConfig(extraction=config)
        tissue = self._make_tissue_mask()
        result = generate_patch_grid(
            grid_config, 1024, 1024, [1.0, 2.0, 4.0], tissue_mask=tissue,
        )
        # 1024px slide, 256px footprint, 128px stride.
        # Positions: 0,128,256,384,512,640,768 → 7 per axis (768+256=1024 ≤ boundary).
        # 896+256=1152 > 1024 → excluded. So 7×7 = 49.
        assert result.patch_count == 49

    def test_empty_tissue_no_patches(self):
        mask = np.zeros((256, 256), dtype=np.uint8)
        tissue = TissueMaskResult(
            mask=mask, mask_width=256, mask_height=256,
            level0_width=4096, level0_height=4096, tissue_fraction=0.0,
        )
        config = PatchExtractionConfig(
            resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL,
            native_level=0,
            min_tissue_fraction=0.1,
        )
        grid_config = PatchGridConfig(extraction=config)
        result = generate_patch_grid(
            grid_config, 4096, 4096, [1.0, 2.0, 4.0], tissue_mask=tissue,
        )
        assert result.patch_count == 0
        assert result.accepted_count == 0

    def test_patch_record_fields(self):
        config = PatchExtractionConfig(
            resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL,
            native_level=0,
        )
        grid_config = PatchGridConfig(extraction=config)
        tissue = self._make_tissue_mask()
        result = generate_patch_grid(
            grid_config, 4096, 4096, [1.0, 2.0, 4.0], tissue_mask=tissue,
        )
        p = result.patches[0]
        assert p.patch_id == "p000000"
        assert p.width_level0 == 256
        assert p.height_level0 == 256
        assert p.output_width == 256
        assert p.output_height == 256
        assert p.native_level == 0


class TestTissueFractions:
    def test_full_tissue(self):
        mask = np.full((64, 64), 255, dtype=np.uint8)
        tissue = TissueMaskResult(
            mask=mask, mask_width=64, mask_height=64,
            level0_width=4096, level0_height=4096, tissue_fraction=1.0,
        )
        fractions = compute_tissue_fractions([(0, 0)], 4096, 4096, tissue)
        assert fractions[0] == pytest.approx(1.0)

    def test_no_tissue(self):
        mask = np.zeros((64, 64), dtype=np.uint8)
        tissue = TissueMaskResult(
            mask=mask, mask_width=64, mask_height=64,
            level0_width=4096, level0_height=4096, tissue_fraction=0.0,
        )
        fractions = compute_tissue_fractions([(0, 0)], 4096, 4096, tissue)
        assert fractions[0] == pytest.approx(0.0)

    def test_half_tissue(self):
        mask = np.zeros((64, 64), dtype=np.uint8)
        mask[:32, :] = 255  # top half = tissue
        tissue = TissueMaskResult(
            mask=mask, mask_width=64, mask_height=64,
            level0_width=4096, level0_height=4096, tissue_fraction=0.5,
        )
        fractions = compute_tissue_fractions([(0, 0)], 4096, 4096, tissue)
        assert fractions[0] == pytest.approx(0.5, abs=0.05)


# --------------------------------------------------------------------------- #
# MPP tolerance (HYG-02, D-06)
# --------------------------------------------------------------------------- #
def _target_config(**overrides) -> PatchExtractionConfig:
    kwargs = dict(
        resolution_mode=ExtractionResolutionMode.TARGET_MPP,
        target_mpp_x=0.5,
        target_mpp_y=0.5,
    )
    kwargs.update(overrides)
    return PatchExtractionConfig(**kwargs)


_DS = [1.0, 4.0, 16.0]


class TestMppTolerance:
    def test_mpp_0_5023_accepted_with_default_tolerance(self):
        res = resolve_level0_footprint(_target_config(), 0.5023, 0.5023, _DS)
        assert (res.footprint_w, res.footprint_h) == (256, 256)
        assert res.native_level == 0
        assert res.mpp_tolerance_applied is True
        assert res.effective_mpp_x == pytest.approx(0.5023)
        assert res.effective_mpp_y == pytest.approx(0.5023)

    def test_mpp_0_5005_accepted(self):
        res = resolve_level0_footprint(_target_config(), 0.5005, 0.5005, _DS)
        assert (res.footprint_w, res.footprint_h) == (256, 256)
        assert res.mpp_tolerance_applied is True

    def test_tolerance_zero_is_strict(self):
        cfg = _target_config(mpp_tolerance=0.0)
        with pytest.raises(MppOutOfToleranceError, match="finer"):
            resolve_level0_footprint(cfg, 0.5023, 0.5023, _DS)
        # An exactly matching slide still passes and applies nothing.
        res = resolve_level0_footprint(cfg, 0.5, 0.5, _DS)
        assert res.mpp_tolerance_applied is False
        assert (res.footprint_w, res.footprint_h) == (256, 256)

    def test_outside_tolerance_raises_mpp_out_of_tolerance_error(self):
        with pytest.raises(MppOutOfToleranceError, match="finer") as exc_info:
            resolve_level0_footprint(_target_config(), 0.53, 0.53, _DS)
        assert isinstance(exc_info.value, ValueError)
        assert exc_info.value.mpp_tolerance == 0.05
        assert exc_info.value.slide_mpp_x == 0.53
        assert exc_info.value.target_mpp_y == 0.5
        assert "0.05" in str(exc_info.value)

    def test_edge_of_tolerance(self):
        ok = resolve_level0_footprint(_target_config(), 0.5263, 0.5263, _DS)
        assert ok.mpp_tolerance_applied is True
        assert (ok.footprint_w, ok.footprint_h) == (256, 256)
        with pytest.raises(MppOutOfToleranceError):
            resolve_level0_footprint(_target_config(), 0.5264, 0.5264, _DS)

    def test_not_applied_for_cmu1_mpp(self):
        res = resolve_level0_footprint(_target_config(), 0.499, 0.499, _DS)
        assert (res.footprint_w, res.footprint_h) == (257, 257)
        assert res.mpp_tolerance_applied is False

    def test_not_applied_for_40x(self):
        for slide_mpp, expected in ((0.2520, 508), (0.2325, 551), (0.2265, 565)):
            res = resolve_level0_footprint(_target_config(), slide_mpp, slide_mpp, _DS)
            assert res.footprint_w == expected, slide_mpp
            assert res.mpp_tolerance_applied is False
        # 0.525 is still inside the tolerance and clamps like the other 20x slides.
        assert resolve_level0_footprint(_target_config(), 0.525, 0.525, _DS).footprint_w == 256
        assert resolve_level0_footprint(_target_config(), 0.504, 0.504, _DS).footprint_w == 256

    def test_anisotropic_axis_clamp(self):
        res = resolve_level0_footprint(_target_config(), 0.5023, 0.499, _DS)
        assert res.footprint_w == 256
        assert res.footprint_h == 257
        assert res.mpp_tolerance_applied is True
        assert res.native_level == 0
        assert res.effective_mpp_x == pytest.approx(0.5023)
        assert res.effective_mpp_y == pytest.approx(0.499 * 257 / 256)

    def test_native_level_ignores_tolerance(self):
        cfg = PatchExtractionConfig(
            resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL,
            native_level=1,
            mpp_tolerance=0.10,
        )
        res = resolve_level0_footprint(cfg, 0.5023, 0.5023, _DS)
        assert (res.footprint_w, res.footprint_h, res.native_level) == (1024, 1024, 1)
        assert res.mpp_tolerance_applied is False

    def test_allow_upsampling_keeps_legacy_behaviour(self):
        cfg = _target_config(allow_upsampling=True)
        res = resolve_level0_footprint(cfg, 0.5023, 0.5023, _DS)
        assert (res.footprint_w, res.footprint_h) == (255, 255)
        assert res.mpp_tolerance_applied is False
        # Genuinely finer-than-native requests also keep working.
        cfg = _target_config(allow_upsampling=True, target_mpp_x=0.25, target_mpp_y=0.25)
        assert resolve_level0_footprint(cfg, 0.5, 0.5, _DS).footprint_w == 128

    def test_invalid_tolerance_raises(self):
        for bad in (-0.01, 0.1000001):
            with pytest.raises(ValueError, match="mpp_tolerance"):
                PatchExtractionConfig(mpp_tolerance=bad)
        assert PatchExtractionConfig(mpp_tolerance=0.0).mpp_tolerance == 0.0
        assert PatchExtractionConfig(mpp_tolerance=0.10).mpp_tolerance == 0.10

    def test_compute_level0_footprint_wrapper_unchanged(self):
        cases = [
            (_target_config(), 0.5023, 0.5023),
            (_target_config(), 0.499, 0.499),
            (_target_config(), 0.2520, 0.2520),
            (
                PatchExtractionConfig(
                    resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL, native_level=1
                ),
                None,
                None,
            ),
        ]
        for cfg, mx, my in cases:
            assert compute_level0_footprint(cfg, mx, my, _DS) == resolve_level0_footprint(
                cfg, mx, my, _DS
            ).as_tuple()


# --------------------------------------------------------------------------- #
# Extraction identity regression goldens (HYG-02, D-08)
# --------------------------------------------------------------------------- #
CMU1_SLIDE_ID = "slide_f1b85e66658ec8c9"
CMU1_MASK_ID = "mask_bca7cc324f46078c"
SYNTHETIC_SLIDE_ID = "slide_5ba9d48a1b38abdf"


def _cmu1_native_config() -> PatchExtractionConfig:
    return PatchExtractionConfig(
        resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL,
        native_level=0,
        min_tissue_fraction=0.1,
        max_patch_count=5000,
    )


class TestExtractionIdentityRegression:
    """Pinned identities of artifacts that already exist on disk or in caches."""

    def test_cache_key_golden_native_cmu1(self):
        assert _cmu1_native_config().cache_key() == (
            "patch_extraction_v1:1.0.0|ow=256|oh=256|rm=native_level|tmx=None|tmy=None"
            "|nl=0|sx=None|sy=None|mtf=0.1|bp=skip|mc=5000"
        )

    def test_extraction_id_golden_cmu1(self):
        from wsi_ai.imaging.patch_manifest import compute_extraction_id

        assert (
            compute_extraction_id(CMU1_SLIDE_ID, _cmu1_native_config(), None, CMU1_MASK_ID)
            == "ext_8517d0cebf0b6e74"
        )

    def test_extraction_id_golden_synthetic(self):
        from wsi_ai.imaging.patch_manifest import compute_extraction_id

        config = PatchExtractionConfig(
            resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL, native_level=0
        )
        assert (
            compute_extraction_id(SYNTHETIC_SLIDE_ID, config, None, None)
            == "ext_71127863600863c3"
        )

    def test_extraction_id_golden_target_mode_not_applied(self):
        from wsi_ai.imaging.patch_manifest import compute_extraction_id

        config = PatchExtractionConfig(
            resolution_mode=ExtractionResolutionMode.TARGET_MPP,
            target_mpp_x=0.5,
            target_mpp_y=0.5,
            min_tissue_fraction=0.1,
            max_patch_count=100_000,
        )
        assert (
            compute_extraction_id(CMU1_SLIDE_ID, config, None, CMU1_MASK_ID)
            == "ext_71d11269347b7894"
        )

    def test_cache_key_includes_tolerance_only_when_applied(self):
        config = _target_config(min_tissue_fraction=0.1)
        base = config.cache_key()
        assert "mpt=" not in base
        assert config.cache_key(mpp_tolerance_applied=False) == base
        assert config.cache_key(mpp_tolerance_applied=True) == base + "|mpt=0.05"

    def test_config_dict_unchanged_when_not_applied(self):
        from wsi_ai.imaging.patch_manifest import _config_to_dict

        assert _config_to_dict(_cmu1_native_config()) == {
            "output_width": 256,
            "output_height": 256,
            "resolution_mode": "native_level",
            "target_mpp_x": None,
            "target_mpp_y": None,
            "native_level": 0,
            "stride_x": None,
            "stride_y": None,
            "min_tissue_fraction": 0.1,
            "boundary_policy": "skip",
            "max_patch_count": 5000,
        }
        assert _config_to_dict(_target_config(), mpp_tolerance_applied=False) == _config_to_dict(
            _target_config()
        )

    def test_config_dict_records_tolerance_when_applied(self):
        from wsi_ai.imaging.patch_manifest import _config_to_dict

        d = _config_to_dict(_target_config(), mpp_tolerance_applied=True)
        assert len(d) == 12
        assert d["mpp_tolerance"] == 0.05


# --------------------------------------------------------------------------- #
# Explicit patch-count limits (HYG-02, D-11)
# --------------------------------------------------------------------------- #
class TestPatchLimits:
    """4096x4096 native-L0 grid: 16 x 16 = 256 candidates, all tissue."""

    @staticmethod
    def _config(**overrides) -> PatchExtractionConfig:
        return PatchExtractionConfig(
            resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL,
            native_level=0,
            **overrides,
        )

    @staticmethod
    def _tissue() -> TissueMaskResult:
        return TissueMaskResult(
            mask=np.full((256, 256), 255, dtype=np.uint8),
            mask_width=256,
            mask_height=256,
            level0_width=4096,
            level0_height=4096,
            tissue_fraction=1.0,
        )

    def _grid(self, extraction, **grid_kwargs):
        return generate_patch_grid(
            PatchGridConfig(extraction=extraction, **grid_kwargs),
            4096, 4096, [1.0, 2.0, 4.0], tissue_mask=self._tissue(),
        )

    def test_candidate_cap_raises(self):
        with pytest.raises(PatchCountLimitError) as exc_info:
            self._grid(self._config(), max_grid_patches=10)
        err = exc_info.value
        assert isinstance(err, ValueError)
        assert err.limit_name == "max_grid_patches"
        assert err.limit == 10
        assert err.required == 256  # analytic columns x rows, not the truncated 10
        assert "max_grid_patches=10" in str(err)

    def test_candidate_cap_exact_limit_ok(self):
        result = self._grid(self._config(), max_grid_patches=256)
        assert result.total_candidates == 256

    def test_accepted_cap_raises(self):
        with pytest.raises(PatchCountLimitError) as exc_info:
            self._grid(self._config(max_patch_count=100))
        err = exc_info.value
        assert err.limit_name == "max_patch_count"
        assert err.limit == 100
        assert err.required == 256

    def test_accepted_cap_exact_limit_ok(self):
        result = self._grid(self._config(max_patch_count=256))
        assert result.accepted_count == 256

    def test_grid_result_reports_tolerance_and_effective_mpp(self):
        target = PatchExtractionConfig(
            resolution_mode=ExtractionResolutionMode.TARGET_MPP,
            target_mpp_x=0.5,
            target_mpp_y=0.5,
        )
        result = generate_patch_grid(
            PatchGridConfig(extraction=target), 4096, 4096, [1.0, 2.0, 4.0],
            slide_mpp_x=0.5023, slide_mpp_y=0.5023,
        )
        assert result.mpp_tolerance == 0.05
        assert result.mpp_tolerance_applied is True
        assert result.effective_mpp_x == pytest.approx(0.5023)
        native = self._grid(self._config())
        assert native.mpp_tolerance is None
        assert native.mpp_tolerance_applied is False
