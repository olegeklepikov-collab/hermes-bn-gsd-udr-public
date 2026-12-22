#!/usr/bin/env bash
# Профиль и рабочие каталоги этой копии Hermes BN.
export HERMES_BN_ROOT='__HERMES_BN_ROOT__'
unset PYTHONPATH PYTHONHOME VIRTUAL_ENV HERMES_PROFILE HERMES_ACTIVE_PROFILE
unset HERMES_DESKTOP_REMOTE_URL HERMES_DESKTOP_REMOTE_TOKEN HERMES_INFERENCE_MODEL
unset OPENAI_API_KEY OPENAI_BASE_URL OPENROUTER_API_KEY ANTHROPIC_API_KEY
unset GH_TOKEN GITHUB_TOKEN CLAUDE_CODE_OAUTH_TOKEN ANTHROPIC_TOKEN
export HERMES_HOME="$HERMES_BN_ROOT/data"
export HERMES_SHARED_AUTH_DIR="$HERMES_HOME/shared"
export HERMES_DESKTOP_USER_DATA_DIR="$HERMES_BN_ROOT/desktop-data"
export HERMES_DESKTOP_HERMES_ROOT="$HERMES_BN_ROOT/hermes-agent"
export HERMES_DESKTOP_APP_NAME='Hermes BN'
export HERMES_DESKTOP_CWD="$HERMES_BN_ROOT/workspace"
export PATH="$HERMES_BN_ROOT/bin:$HERMES_BN_ROOT/runtime/node/bin:$HERMES_BN_ROOT/hermes-agent/venv/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export TMPDIR="$HERMES_BN_ROOT/tmp"
export XDG_CACHE_HOME="$HERMES_BN_ROOT/cache"
export XDG_CONFIG_HOME="$HERMES_BN_ROOT/config"
export XDG_DATA_HOME="$HERMES_BN_ROOT/local-data"
export XDG_STATE_HOME="$HERMES_BN_ROOT/local-state"
export GH_CONFIG_DIR="$HERMES_BN_ROOT/config/gh"
export CLAUDE_CONFIG_DIR="$HERMES_BN_ROOT/config/claude"
export UV_CACHE_DIR="$HERMES_BN_ROOT/cache/uv"
export UV_PYTHON_INSTALL_DIR="$HERMES_BN_ROOT/runtime/python"
export UV_PYTHON_BIN_DIR="$HERMES_BN_ROOT/bin"
export UV_TOOL_DIR="$HERMES_BN_ROOT/runtime/uv-tools"
export UV_TOOL_BIN_DIR="$HERMES_BN_ROOT/bin"
export npm_config_cache="$HERMES_BN_ROOT/cache/npm"
export npm_config_devdir="$HERMES_BN_ROOT/cache/node-gyp"
export npm_config_prefix="$HERMES_BN_ROOT/runtime/node"
export ELECTRON_CACHE="$HERMES_BN_ROOT/cache/electron"
export ELECTRON_BUILDER_CACHE="$HERMES_BN_ROOT/cache/electron-builder"
export PLAYWRIGHT_BROWSERS_PATH="$HERMES_BN_ROOT/runtime/browsers"
export HF_HOME="$HERMES_BN_ROOT/cache/huggingface"
export TORCH_HOME="$HERMES_BN_ROOT/cache/torch"
export NODE_REPL_HISTORY="$HERMES_BN_ROOT/local-state/node_history"
