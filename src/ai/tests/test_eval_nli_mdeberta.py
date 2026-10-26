"""The pinned mDeBERTa NLI scorer against the real weights (17-16; D-28, RESEARCH A6).

Eval environment only (``experiments/.venv-eval``, created in 17-17): every test skips through ``requires_nli_model``
until transformers, torch and the verified weights in ``data/models/evaluators`` are all present. The toy pairs are
generic everyday sentences, not clinical data; they check plumbing (label order, offline load, padding), not accuracy.
"""

from __future__ import annotations

import os
import socket

import pytest
from conftest import EVALUATOR_WEIGHTS_DIR, requires_nli_model

pytestmark = requires_nli_model

EN_ENTAIL = ("A man is playing a guitar on the stage.", "A man is playing an instrument.")
EN_CONTRA = ("The room is completely empty.", "The room is full of people.")
VI_ENTAIL = ("Một người đàn ông đang chơi guitar trên sân khấu.", "Một người đàn ông đang chơi nhạc cụ.")
VI_CONTRA = ("Căn phòng hoàn toàn trống rỗng.", "Căn phòng đông nghịt người.")


def _model_dir():
    from wsi_ai.evaluation.evaluator_specs import get_evaluator_spec
    from wsi_ai.evaluation.evaluator_weights import evaluator_dir

    return evaluator_dir(get_evaluator_spec("nli_mdeberta_v3_xnli"), EVALUATOR_WEIGHTS_DIR)


@pytest.fixture(scope="module")
def scorer():
    from wsi_ai.evaluation.nli_mdeberta import MDebertaNliScorer

    return MDebertaNliScorer(_model_dir())


def test_mdeberta_label_order(scorer) -> None:
    from wsi_ai.evaluation.nli import LABELS

    id2label = {int(k): v for k, v in scorer._model.config.id2label.items()}
    assert id2label == {0: "entailment", 1: "neutral", 2: "contradiction"}
    entail, contra = scorer.score([EN_ENTAIL, EN_CONTRA])
    # The probability vector is in LABELS order: the winning index names the winning label.
    assert entail.probs.index(max(entail.probs)) == LABELS.index("entailment") == 0
    assert contra.probs.index(max(contra.probs)) == LABELS.index("contradiction") == 2
    assert (entail.label, contra.label) == ("entailment", "contradiction")


def test_mdeberta_offline_load_socket_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    from wsi_ai.evaluation.nli_mdeberta import MDebertaNliScorer

    attempts: list[object] = []

    def refuse(*args, **kwargs):
        attempts.append(args)
        raise OSError("network access is blocked in this test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    fresh = MDebertaNliScorer(_model_dir())
    results = fresh.score([EN_ENTAIL, VI_CONTRA])
    assert os.environ["HF_HUB_OFFLINE"] == "1"
    assert [r.label for r in results] == ["entailment", "contradiction"]
    assert attempts == [], "loading or scoring tried to reach the network"


@pytest.mark.parametrize(
    ("pair", "expected"),
    [(EN_ENTAIL, "entailment"), (EN_CONTRA, "contradiction"), (VI_ENTAIL, "entailment"), (VI_CONTRA, "contradiction")],
    ids=["en-entail", "en-contradict", "vi-entail", "vi-contradict"],
)
def test_mdeberta_entails_toy_pairs_en_vi(scorer, pair, expected) -> None:
    (result,) = scorer.score([pair])
    assert result.label == expected, result.probs
    assert max(result.probs) > 0.5
    assert abs(sum(result.probs) - 1.0) < 1e-4
    assert result.truncated is False


def test_mdeberta_batch_equals_single(scorer) -> None:
    from wsi_ai.evaluation.nli_mdeberta import BATCH_SIZE

    filler = "The sample was fixed, sectioned and stained before review. "
    pairs = [
        (filler * (1 + (i * 7) % 23) + EN_ENTAIL[0], hypothesis)
        for i, hypothesis in enumerate([EN_ENTAIL[1], EN_CONTRA[1], VI_ENTAIL[1]] * 6)
    ]
    assert len(pairs) > BATCH_SIZE  # more than one batch, with very different lengths so padding is real
    batch = scorer.score(pairs)
    for pair, from_batch in zip(pairs, batch):
        (alone,) = scorer.score([pair])
        for a, b in zip(from_batch.probs, alone.probs):
            # fp32 padding noise on CPU is below 1e-3; a missing attention mask moves a probability by about 0.2.
            assert abs(a - b) < 5e-3
        assert from_batch.label == alone.label
    # A premise far beyond 512 tokens is cut and counted; the short ones are not.
    long_pair = ("word " * 3000, "A man is playing an instrument.")
    before = scorer.truncated_count
    flags = [r.truncated for r in scorer.score([EN_ENTAIL, long_pair])]
    assert flags == [False, True]
    assert scorer.truncated_count == before + 1
