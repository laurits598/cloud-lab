
# Notes


## VRAM
---
When the GPU runs inference, it needs fast access to those weights. If they don't fit in VRAM:

- It has to fetch them from system RAM over PCIe.
- RAM is 5–20× slower (and much lower bandwidth) than VRAM.
- The GPU spends most of its time waiting instead of computing.

VRAM is imprtant in **generative AI**.

Raspberry Pi's AI HAT (Hailo chip) is trash at generative AI, due to it having almost no VRAM.
It is however capable of running other types of AI applications, such as small neural networks, anomaly detection, image processing, etc..
---
