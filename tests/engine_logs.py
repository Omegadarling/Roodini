# SPDX-License-Identifier: Apache-2.0
"""What ComfyUI writes when it starts, for the tests of the start doctor and of the engine's setup. Taken from real starts of
ComfyUI 0.45.0 with --quick-test-for-ci, shortened, with other folders; colours, line ends and harmless noise are as they came."""

HOME = "C:\\Roodini\\ComfyUI\\ComfyUI_windows_portable"
CARD = "cuda:0 NVIDIA GeForce RTX 4060 Laptop GPU : cudaMallocAsync"
OURS = ("roodini-nodes", "comfyui-inpaint-nodes")


def info(*lines: str) -> list[str]:
    return [f"\x1b[32m[INFO]\x1b[0m {line}" for line in lines]


def text(lines: list[str]) -> str:
    return "\r\n".join(lines) + "\r\n"


# Harmless, although it reads like trouble: parts this computer has no use for.
NOISE = info(
    "setup plugin alembic.autogenerate.schemas",
    "Found comfy_kitchen backend hip: {'available': False, 'disabled': False, 'unavailable_reason': 'PyTorch ROCm/HIP "
    "runtime not available', 'capabilities': []}",
    "Found comfy_kitchen backend triton: {'available': False, 'disabled': True, 'unavailable_reason': \"ImportError: No "
    "module named 'triton'\", 'capabilities': []}",
    "Found comfy_kitchen backend ascend: {'available': False, 'disabled': False, 'unavailable_reason': \"torch-npu is not "
    "installed: No module named 'torch_npu'\", 'capabilities': []}",
    "Checkpoint files will always be loaded safely.",
)


def loaded(names=OURS, failed=()) -> list[str]:
    """The list of add-ons at the end. Its headline stands in a line of its own."""
    rows = [f"   0.0 seconds{' (IMPORT FAILED)' if name in failed else ''}: {HOME}\\ComfyUI\\custom_nodes\\{name}"
            for name in ("websocket_image_save.py", *names)]
    return [*info(""), "Import times for custom nodes:", *info(*rows, "", "Using RAM pressure cache.")]


def add_on_trouble(name: str, error: str) -> list[str]:
    """What an add-on that does not load writes: a whole traceback as one warning, and one line that names it."""
    return ["\x1b[1m\x1b[33m[WARNING]\x1b[0m Traceback (most recent call last):",
            f'  File "{HOME}\\ComfyUI\\nodes.py", line 2412, in load_custom_node',
            "    module_spec.loader.exec_module(module)",
            f'  File "{HOME}\\ComfyUI\\custom_nodes\\{name}\\__init__.py", line 3, in <module>',
            "    import something",
            error,
            "",
            f"\x1b[1m\x1b[33m[WARNING]\x1b[0m Cannot import {HOME}\\ComfyUI\\custom_nodes\\{name} module for custom nodes: "
            f"{error.partition(': ')[2]}"]


def healthy(device: str = CARD, vram: int = 8188, ram: int = 32606, names=OURS, failed=(), trouble=()) -> str:
    """A start that comes to its end. ``trouble``: more lines, before the list of add-ons."""
    return text([
        *NOISE,
        *info(f"Total VRAM {vram} MB, total RAM {ram} MB", "pytorch version: 2.14.1+cu130", "Set vram state to: NORMAL_VRAM",
              f"Device: {device}", "Using pytorch attention", "ComfyUI version: 0.45.0",
              "No OpenGL_accelerate module loaded: No module named 'OpenGL_accelerate'"),
        *trouble,
        *loaded(names, failed),
    ])


def on_processor(ram: int = 32606, **more) -> str:
    return healthy("cpu", ram, ram, **more)


def ends_with(*last: str) -> str:
    """A start that breaks off with a traceback, whose last lines are ``last``."""
    return text([
        *NOISE,
        "Traceback (most recent call last):",
        f'  File "{HOME}\\ComfyUI\\main.py", line 268, in <module>',
        "    import execution",
        f'  File "{HOME}\\ComfyUI\\comfy\\model_management.py", line 364, in <module>',
        "    total_vram = get_total_memory(get_torch_device()) / (1024 * 1024)",
        "                                  ~~~~~~~~~~~~~~~~^^",
        *last,
    ])


NO_CARD = ends_with("RuntimeError: No CUDA GPUs are available")
OLD_DRIVER = ends_with(
    "RuntimeError: The NVIDIA driver on your system is too old (found version 12060). Please update your GPU driver by "
    "downloading and installing a new version from the URL: http://www.nvidia.com/Download/index.aspx Alternatively, go to: "
    "https://pytorch.org to install a PyTorch version that has been compiled with your version of the CUDA driver.")
BLOCKED = ends_with(
    'OSError: [WinError 4551] An Application Control policy has blocked this file. Error loading "'
    f'{HOME}\\python_embeded\\Lib\\site-packages\\torch\\lib\\shm.dll" or one of its dependencies.')
CRASH = text([*NOISE, "Windows fatal exception: access violation", "",
              "Current thread 0x00001a2c (most recent call first):",
              f'  File "{HOME}\\python_embeded\\Lib\\site-packages\\torch\\cuda\\__init__.py", line 591 in _lazy_init'])
CRASHED = 0xC0000005  # the number Windows ends such a program with

# PyTorch about a card it has no code for: a warning in the middle of a start that goes on (its newer words, then its older).
OLD_CARD = [
    f"{HOME}\\python_embeded\\Lib\\site-packages\\torch\\cuda\\__init__.py:304: UserWarning: ",
    "    Found GPU0 NVIDIA GeForce GTX 1080 Ti which is of cuda capability 6.1.",
    "    Minimum and Maximum cuda capability supported by this version of PyTorch is",
    "    (7.5) - (12.0)",
    "    ",
    "  warnings.warn(",
]
OLD_CARD_BEFORE = [
    f"{HOME}\\python_embeded\\Lib\\site-packages\\torch\\cuda\\__init__.py:230: UserWarning: ",
    "NVIDIA GeForce GTX 1080 Ti with CUDA capability sm_61 is not compatible with the current PyTorch installation.",
    "The current PyTorch install supports CUDA capabilities sm_75 sm_80 sm_86 sm_90 sm_100 sm_120.",
    "If you want to use the NVIDIA GeForce GTX 1080 Ti GPU with PyTorch, please check the instructions at "
    "https://pytorch.org/get-started/locally/",
]
