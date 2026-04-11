# ACP SDK Distribution

## Standard Wheel (Python source)
```bash
bash build-wheel.sh
# Output: ../../dist/acp_sdk-0.1.0-py3-none-any.whl
```

## Binary-Hardened Wheel (Cython-compiled)
```bash
bash build-binary.sh
# Output: ../../dist/acp_sdk-0.1.0-py3-none-any.whl (with .so/.pyd binaries)
```

The binary build compiles `guard.py` and `licensing.py` to native machine code using Cython, preventing:
- Source code inspection
- License bypass attempts
- Control tampering

## Client Installation
```bash
pip install acp_sdk-0.1.0-py3-none-any.whl
```

## Integration (1 line)
```python
from acp import govern
compiled = govern(graph.compile(), "my-agent", bu="default", budget=5.0)
```
