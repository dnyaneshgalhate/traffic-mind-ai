"""Lightweight CNN over log-Mel windows (PyTorch)."""
from __future__ import annotations

import torch
import torch.nn as nn


class SirenCNN(nn.Module):
    def __init__(self, n_mels: int = 64, classes: int = 2) -> None:
        super().__init__()

        def block(i: int, o: int) -> nn.Sequential:
            return nn.Sequential(nn.Conv2d(i, o, 3, padding=1), nn.BatchNorm2d(o), nn.ReLU(inplace=True), nn.MaxPool2d(2))

        self.features = nn.Sequential(block(1, 16), block(16, 32), block(32, 64))
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.drop = nn.Dropout(0.3)
        self.fc = nn.Linear(64, classes)

    def forward(self, x: torch.Tensor) -> torch.Tensor:  # x: (B,1,n_mels,frames)
        x = self.pool(self.features(x)).flatten(1)
        return self.fc(self.drop(x))
