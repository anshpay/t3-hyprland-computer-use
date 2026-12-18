# Use the browser you already have open

T3 Preview, the ChatGPT browser extension and Claude in Chrome have separate connections. Name the one you want in the request. A page title alone cannot tell you which tool opened it.

## Codex and the ChatGPT extension

1. Set up [OpenAI's Chrome extension](https://learn.chatgpt.com/docs/chrome-extension) in the target browser profile. We tested Brave on Linux. Keep ChatGPT Desktop and the browser running.
2. In T3, check which Codex instance and [Codex home](https://github.com/pingdotgg/t3code/blob/v0.1.16/docs/user/providers-codex.md#openai-chrome-extension) the project uses. The browser plugin and runtime must be available to that instance. An isolated CLI profile can have a working login and still lack browser tools.
3. Start a fresh approval-required session. Ask for the official ChatGPT extension by name. Use the test below and confirm that the tab appears in the intended browser.

On our machine the first client exposed `cua_repl.js` but failed with “The browser access host is unavailable.” Starting ChatGPT Desktop registered its own `node_repl.js` browser runtime in the active profile. The working setup used the bundled Chrome skill and local copies of the official plugin assets in that same profile. Cross-profile symlinks failed the runtime's trusted-path check.

Our trusted project's Codex configuration enabled the following bundled plugins. These entries only enable assets already installed by the provider. Use them only if your provider version has the same plugin names and you trust the project. Preserve existing settings.

```toml
[plugins."chrome@openai-bundled"]
enabled = true

[plugins."browser@openai-bundled"]
enabled = true

[plugins."unified-computer-use@openai-bundled"]
enabled = true
```

Use the provider's plugin manager to install or refresh missing components. Keep the runtime's code trust checks intact. Never copy login files, cookies or complete provider profiles. This repository ships no provider binaries or browser extensions.

## Claude Code and Claude in Chrome

1. Install [Claude in Chrome](https://code.claude.com/docs/en/chrome) and connect it to the same supported Anthropic account as Claude Code.
2. For [T3 Code 0.1.16](https://github.com/pingdotgg/t3code/blob/v0.1.16/docs/user/providers-claude.md#claude-in-chrome), append `--chrome` to the Claude instance's launch arguments. Preserve the other arguments. A dedicated instance keeps the change scoped. Our test used the Claude user setting `CLAUDE_CODE_ENABLE_CFC=1`, which affects other Claude Code sessions too.
3. If the native host needs registration, run `claude --chrome` interactively and use `/chrome` to check the connection. Start a fresh T3 session after setup.

## Verify the connection in T3

Use one of these prompts in an approval-required session. Review site permissions before accepting. If access is denied, stop and leave existing tabs alone.

> Use the official ChatGPT extension in Brave. Open https://example.com/ in one new tab. Read the title and a short line of visible text. Close only your new tab. If the extension is unavailable, stop and report the error. Do not switch browsers or use a web fetch.

> Use Claude in Chrome. Open https://example.com/ in one new tab. Read the title and a short line of visible text. Close only your new tab. If the extension is unavailable, stop and report the error. Do not switch browsers or use a web fetch.

Check both the visible tab and the tool activity in T3. We saw **Example Domain** in both live tests. A successful test applies to that connection and site only. Each extension handles its own approvals. The desktop stop command only revokes the Hyprland grant.
