"""Generate the synthetic full-model T1 GPU resource probe notebook."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path


HERE = Path(__file__).resolve().parent


def cell(kind: str, source: str) -> dict:
    result = {"cell_type": kind, "metadata": {}, "source": textwrap.dedent(source).strip().splitlines(True)}
    if kind == "code":
        result.update(execution_count=None, outputs=[])
    return result


cells = [
    cell("markdown", """
        # T1 full-model resource probe (synthetic)

        Attach the private `wsi-code-t1-contract` dataset with the bundle from
        `a07ceee8` or newer. Use a T4 GPU and Internet for package installation.
        This notebook measures one complete ContextMIL + real-grid TransMIL
        optimizer step on synthetic 1024-dimensional bags and full-bag inference.
        It reads no slide, feature cache, patient label or held-out set. The
        result is a resource measurement, never a classification result.
    """),
    cell("code", """
        import gc
        import glob
        import hashlib
        import json
        import os
        import subprocess
        import sys
        import tempfile
        import time
        from pathlib import Path

        bundles = sorted(Path(p) for p in glob.glob('/kaggle/input/**/wsi-code-*.bundle', recursive=True))
        assert len(bundles) == 1, f'Attach exactly one code bundle; found {len(bundles)}'
        BUNDLE = bundles[0]
        CODE = Path(tempfile.mkdtemp(prefix='t1-resource-')) / 'repo'
        subprocess.run(['git', 'clone', '-q', str(BUNDLE), str(CODE)], check=True)
        SHA = subprocess.check_output(['git', '-C', str(CODE), 'rev-parse', 'HEAD'], text=True).strip()
        subprocess.run(['git', '-C', str(CODE), 'merge-base', '--is-ancestor', 'a07ceee8', 'HEAD'], check=True)
        assert not subprocess.check_output(['git', '-C', str(CODE), 'status', '--porcelain'], text=True).strip()
        DIGEST = hashlib.sha256(BUNDLE.read_bytes()).hexdigest()
        subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', '--no-cache-dir',
                        '-e', str(CODE / 'src/ai[ml,dev]'), 'openslide-bin'], check=True)
        sys.path.insert(0, str(CODE / 'src/ai'))
        from wsi_ai.models.context_mil import ContextMIL, ContextMILConfig
        from wsi_ai.privacy import assert_committed_json_clean
        from wsi_ai.runtime.gpu_session import gpu_session
        import torch
    """),
    cell("code", """
        OUT = Path('/kaggle/working/t1-resource')
        OUT.mkdir(parents=True, exist_ok=True)
        rows = []
        host = {'code_sha': SHA, 'bundle_sha256': DIGEST, 'bundle': BUNDLE.name,
                'image': os.environ.get('KAGGLE_DOCKER_IMAGE'), 'python': sys.version.split()[0],
                'torch': torch.__version__, 'synthetic': True}
        with gpu_session(device='cuda', mode='auto', holder_kind='cli',
                         holder_id='t1_resource', purpose='T1 synthetic resource probe',
                         lock_path=OUT / 'gpu.lock', min_free_bytes=2 * 1024**3) as session:
            assert torch.cuda.is_available(), 'T4 GPU required; CPU result is not comparable.'
            device = torch.device('cuda:0')
            assert torch.cuda.get_device_capability(device) == (7, 5), 'Expected Kaggle T4 (sm_75).'
            properties = torch.cuda.get_device_properties(device)
            host.update(gpu=properties.name, gpu_total_mib=round(properties.total_memory / 2**20),
                        lease=session.summary())
            torch.manual_seed(20)
            torch.cuda.manual_seed_all(20)

            def trial(n, training):
                model = ContextMIL(ContextMILConfig(
                    in_dim=1024, num_classes=2, hidden_dim=256, attention_dim=128,
                    dropout=0.25, mixer='transmil', mixer_config={'tile_size': 128},
                )).to(device)
                # A wide grid stresses PPEG tiling while every patch still has a unique cell.
                positions = torch.arange(n, device=device)
                coords = torch.stack((positions // 512, positions % 512), dim=1)
                bag = torch.randn(n, 1024, device=device)
                optimizer = torch.optim.AdamW(model.parameters(), lr=1e-4, weight_decay=5e-4) if training else None
                torch.cuda.synchronize(device)
                torch.cuda.reset_peak_memory_stats(device)
                started = time.perf_counter()
                try:
                    if training:
                        model.train()
                        out = model(bag, coords=coords)
                        loss = torch.nn.functional.cross_entropy(out.logits[None], torch.zeros(1, dtype=torch.long, device=device))
                        loss.backward()
                        optimizer.step()
                        optimizer.zero_grad(set_to_none=True)
                    else:
                        model.eval()
                        with torch.inference_mode():
                            out = model(bag, coords=coords)
                    torch.cuda.synchronize(device)
                    peak = torch.cuda.max_memory_reserved(device)
                    return {'tokens': n, 'mode': 'train_step' if training else 'full_bag_inference',
                            'status': 'ok', 'seconds': round(time.perf_counter() - started, 3),
                            'peak_reserved_mib': round(peak / 2**20, 1),
                            'free_after_peak_mib': round((properties.total_memory - peak) / 2**20, 1),
                            'parameters': sum(p.numel() for p in model.parameters())}
                except torch.cuda.OutOfMemoryError:
                    return {'tokens': n, 'mode': 'train_step' if training else 'full_bag_inference',
                            'status': 'oom'}
                finally:
                    del model, bag, coords, optimizer
                    gc.collect()
                    torch.cuda.empty_cache()

            for n in (8192, 4096, 2048):
                result = trial(n, True)
                rows.append(result)
                print(result)
            result = trial(28345, False)
            rows.append(result)
            print(result)

        record = {'schema': 't1-full-model-resource/1', 'task': '20A-02',
                  'host': host, 'measurements': rows,
                  'note': 'Synthetic bags and labels only; no classification performance.'}
        assert_committed_json_clean(record)
        (OUT / 't1_resource.json').write_text(json.dumps(record, indent=2, sort_keys=True) + '\\n', encoding='utf-8')
        assert rows[-1]['status'] == 'ok', 'Full-bag inference did not fit; inspect resource record.'
        print(json.dumps(record, indent=2))
    """),
]

notebook = {
    "cells": cells,
    "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                 "language_info": {"name": "python"}},
    "nbformat": 4,
    "nbformat_minor": 5,
}
(HERE / "t1_resource.ipynb").write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
