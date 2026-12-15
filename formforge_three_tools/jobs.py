"""Background batch generation with progress, cancel and resume.

Jobs live in memory for the lifetime of the server process. Output for a job is written to
storage/output/<job id>/ as it goes, so a cancelled job keeps everything finished so far and
can be resumed from the next record.
"""
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
import time
import uuid
import zipfile
from pathlib import Path

import pandas as pd

from render import render

JOBS = {}
_lock = threading.Lock()


def _source(cfg):
    return cfg.get('source') or cfg['id'].rsplit('_page', 1)[0]


class Job:
    def __init__(self, df, cfgs, opts, out_root, forms_dir, images_dir):
        self.id = uuid.uuid4().hex[:8]
        self.df = df.reset_index(drop=True)
        self.opts = opts
        self.mode = opts.get('mode', 'cycle')
        self.format = opts.get('format', 'jpg')
        self.ground_truth = bool(opts.get('ground_truth', True))
        self.realism = opts.get('realism') or {}
        self.seed = opts.get('seed', 0)
        # In 'all' mode every record gets every selected page, in document order.
        self.cfgs = sorted(cfgs, key=lambda c: (_source(c), c.get('page', 1))) if self.mode == 'all' else list(cfgs)
        self.out_root, self.forms_dir, self.images_dir = Path(out_root), forms_dir, images_dir
        self.dest = self.out_root / self.id
        self.total, self.done = len(self.df), 0
        self.status, self.error, self.warnings = 'queued', None, []
        self.manifest, self.started, self.finished = [], None, None
        self.rate_window = []
        self._cancel = threading.Event()
        self.thread = None

    # ------------------------------------------------------------ control
    def start(self):
        self._cancel.clear()
        self.status, self.error = 'running', None
        self.started = self.started or time.time()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def cancel(self):
        self._cancel.set()

    def to_dict(self):
        eta = None
        if self.status == 'running' and len(self.rate_window) >= 2:
            (t0, d0), (t1, d1) = self.rate_window[0], self.rate_window[-1]
            if d1 > d0:
                eta = round((t1 - t0) / (d1 - d0) * (self.total - self.done))
        d = {'id': self.id, 'status': self.status, 'done': self.done, 'total': self.total, 'error': self.error,
             'warnings': self.warnings, 'eta_seconds': eta, 'mode': self.mode, 'format': self.format}
        if (self.dest / 'manifest.csv').exists() and self.status in ('done', 'cancelled'):
            d['zip'] = f'/api/download/forms_{self.id}.zip'
            d['manifest'] = f'/api/download/{self.id}/manifest.csv'
            if self.ground_truth:
                d['annotations'] = f'/api/download/{self.id}/annotations.jsonl'
        return d

    # ------------------------------------------------------------ work
    def _pages_for(self, i):
        return self.cfgs if self.mode == 'all' else [self.cfgs[(i - 1) % len(self.cfgs)]]

    def _record(self, i):
        """Render and save one record. Runs in a worker thread; returns (manifest row, annotation record)."""
        row = self.df.iloc[i - 1].to_dict()
        pages, truth_pages, files = [], [], []
        for k, cfg in enumerate(self._pages_for(i), 1):
            im, truth, _ = render(cfg, row, i, self.images_dir, self.forms_dir, self.realism, seed=self.seed)
            truth['page'] = k
            pages.append((cfg, im))
            truth_pages.append(truth)
        if self.format == 'pdf':
            out = self.dest / f'form_{i:05d}.pdf'
            dpi = pages[0][0].get('dpi', 150)
            pages[0][1].save(out, 'PDF', save_all=True, append_images=[p[1] for p in pages[1:]], resolution=dpi)
            files.append(out)
            for t in truth_pages:
                t['file'] = out.name
        else:
            for (cfg, im), t in zip(pages, truth_pages):
                if self.mode == 'all':
                    out = self.dest / f'record_{i:05d}' / f'p{t["page"]}_{cfg["id"][:40]}.jpg'  # short: Windows has a 260-char path limit
                else:
                    out = self.dest / cfg['id'] / f'form_{i:05d}.jpg'
                out.parent.mkdir(parents=True, exist_ok=True)
                im.save(out, quality=95, subsampling=0)
                files.append(out)
                t['file'] = str(out.relative_to(self.dest))
        manifest = {'record': i, 'templates': ' | '.join(c['name'] for c, _ in pages),
                    'files': ' | '.join(str(f.relative_to(self.dest)) for f in files)}
        return manifest, {'record': i, 'data': row, 'pages': truth_pages}

    def _run(self):
        try:
            self.dest.mkdir(parents=True, exist_ok=True)
            if self.ground_truth:
                (self.dest / 'annotations').mkdir(exist_ok=True)
            ann_path = self.dest / 'annotations.jsonl'
            workers = max(1, min(4, os.cpu_count() or 1))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                i = self.done + 1
                while i <= self.total:
                    if self._cancel.is_set():
                        self.status = 'cancelled'
                        break
                    batch = list(range(i, min(self.total, i + workers * 2 - 1) + 1))
                    # Results are written in record order, so manifest and annotations stay ordered.
                    for manifest, record in pool.map(self._record, batch):
                        if self.ground_truth:
                            n = record['record']
                            (self.dest / 'annotations' / f'form_{n:05d}.json').write_text(
                                json.dumps(record, indent=1, ensure_ascii=False), encoding='utf-8')
                            with open(ann_path, 'a', encoding='utf-8') as fh:
                                fh.write(json.dumps(record, ensure_ascii=False) + '\n')
                        self.manifest.append(manifest)
                        self.done = manifest['record']
                    self.rate_window = (self.rate_window + [(time.time(), self.done)])[-30:]
                    i = batch[-1] + 1
            if self.status != 'cancelled':
                self.status = 'zipping'
            self._finalise()
            if self.status == 'zipping':
                self.status = 'done'
                self.finished = time.time()
        except Exception as e:  # report instead of dying silently in the thread
            self.status, self.error = 'error', f'{type(e).__name__}: {e}'

    def _finalise(self):
        pd.DataFrame(self.manifest).to_csv(self.dest / 'manifest.csv', index=False)
        zp = self.out_root / f'forms_{self.id}.zip'
        with zipfile.ZipFile(zp, 'w') as z:
            for p in sorted(self.dest.rglob('*')):
                if p.is_file():
                    # Images and PDFs are already compressed; store them to keep zipping fast.
                    kind = zipfile.ZIP_STORED if p.suffix.lower() in ('.jpg', '.pdf') else zipfile.ZIP_DEFLATED
                    z.write(p, p.relative_to(self.dest), compress_type=kind)


def start_job(df, cfgs, opts, out_root, forms_dir, images_dir):
    job = Job(df, cfgs, opts, out_root, forms_dir, images_dir)
    with _lock:
        JOBS[job.id] = job
    job.start()
    return job


def get_job(job_id):
    return JOBS.get(job_id)
