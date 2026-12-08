# Подготовка среды интеграционного аудита

## Восстановление тестовых инструментов в Linux x86_64

Каталоги `.venv-rivals` намеренно не коммитятся и не входят в переносимый snapshot. Нужны Python + PyYAML и npm; можно вместо этого поставить совместимые утилиты в PATH. Ниже — использованные точные npm-пакеты, без выполнения install scripts (проверяйте доверие к пакетам и условия их использования):

```bash
npm install --prefix .venv-rivals/rust --no-audit --no-fund --ignore-scripts \
  @rustbin/cargo-1.88.0-x86_64-unknown-linux-gnu@0.89.0 \
  @rustbin/rustc-1.88.0-x86_64-unknown-linux-gnu@1.88.0 \
  @rustbin/rust-std-1.88.0-x86_64-unknown-linux-gnu@1.88.0 \
  @rustbin/clippy-1.88.0-x86_64-unknown-linux-gnu@0.1.88
mkdir -p .venv-rivals/rust/toolchain
for pair in cargo:cargo rustc:rustc rust-std:rust-std-x86_64-unknown-linux-gnu clippy:clippy-preview; do
  pkg=${pair%%:*}; component=${pair#*:}
  cp -a ".venv-rivals/rust/node_modules/@rustbin/$pkg-1.88.0-x86_64-unknown-linux-gnu/$component/." .venv-rivals/rust/toolchain/
done
npm install --prefix .venv-rivals/go --no-audit --no-fund --ignore-scripts @ttsc/linux-x64@0.39.3
npm install --prefix .venv-rivals/kubectl --no-audit --no-fund --ignore-scripts @aws-cdk/lambda-layer-kubectl-v34@2.2.2
python3 - <<'PY'
from pathlib import Path
from zipfile import ZipFile
archive = Path('.venv-rivals/kubectl/node_modules/@aws-cdk/lambda-layer-kubectl-v34/lib/layer.zip')
out = Path('.venv-rivals/kubectl/bin/kubectl')
out.parent.mkdir(parents=True, exist_ok=True)
with ZipFile(archive) as z:
    out.write_bytes(z.read('kubectl/kubectl'))
out.chmod(0o755)
PY
```

Использованы cargo/rustc/clippy 1.88, Go 1.27.4, kubectl client 1.34.5. При отсутствии gh/инструмента соответствующие проверки — SKIP; действующие GH credentials используются только для read-only запросов, их значения не выводятся. Из-за изменчивых данных GitHub состав PR/run и эффект critical recovery могут меняться; повторные результаты могут отличаться. Сетевой доступ к иным хостам не требуется для самих проверок.

Offline-аудит `scripts/audit_commands.py` для `npx jest` требует доступные в PATH `npx` и локальный `jest`; без них fixture помечается SKIP, даже если npx мог бы использовать npm cache. Установленный, но неработающий Jest остаётся FAIL.
