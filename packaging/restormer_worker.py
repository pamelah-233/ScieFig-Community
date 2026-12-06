"""Run the author's optional Restormer model in the bundled Torch worker."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import numpy as np


MODEL_SIZE = 104763682
MODEL_SHA256 = "8f3513f48bf77cce3f40fd73663ea16d80d88f6487f1f1bae6976e64238a0497"


def restore_image(source, target, weights, device):
    import torch
    from torch.nn import functional as F

    with Path(weights).open("rb") as stream:
        data = stream.read(MODEL_SIZE + 1)
    # TorchScript archives contain executable code. Only load the exact
    # checkpoint published by the authors, using the same bytes we checked.
    if len(data) != MODEL_SIZE or sha256(data).hexdigest() != MODEL_SHA256:
        raise ValueError("focus_model_invalid")
    model = torch.jit.load(BytesIO(data), map_location=device).eval()
    del data

    rgb = np.load(source, allow_pickle=False)
    if rgb.dtype != np.uint8 or rgb.ndim != 3 or rgb.shape[2] != 3 or not rgb.size:
        raise ValueError("focus_unsupported")
    result = np.empty_like(rgb)
    height, width = rgb.shape[:2]
    tile_size, context = 384, 48
    with torch.inference_mode():
        for y in range(0, height, tile_size):
            for x in range(0, width, tile_size):
                end_y, end_x = min(y + tile_size, height), min(x + tile_size, width)
                top, left = max(0, y - context), max(0, x - context)
                tile = rgb[top:min(end_y + context, height), left:min(end_x + context, width)]
                tensor = torch.from_numpy(np.ascontiguousarray(tile)).permute(2, 0, 1)[None]
                tensor = tensor.to(device=device, dtype=torch.float32).div_(255)
                th, tw = tile.shape[:2]
                pad_y, pad_x = (-th) % 8, (-tw) % 8
                if pad_y or pad_x:
                    mode = "reflect" if pad_y < th and pad_x < tw else "replicate"
                    tensor = F.pad(tensor, (0, pad_x, 0, pad_y), mode)
                restored = model(tensor)[0, :, y - top:end_y - top, x - left:end_x - left]
                result[y:end_y, x:end_x] = restored.permute(1, 2, 0).clamp(0, 1).mul(255).round().to(torch.uint8).cpu().numpy()
    np.save(target, result, allow_pickle=False)
