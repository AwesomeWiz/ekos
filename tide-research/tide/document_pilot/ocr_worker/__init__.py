"""M1.9.5D.2 isolated-OCR-worker support.

This package holds the building blocks for running PaddleOCR in a separate,
low-privilege Windows process (see docs/m1-9-5d2-m-a-atomic-staging.md). Only the
M-A milestone is implemented: the Windows filesystem primitives that bind staged
model files to the exact filesystem objects whose contents were verified, closing
the D.1 Finding 2.1 path/handle divergence. The broker, worker process, IPC,
service provisioning and parent engine are intentionally NOT implemented here.
"""
