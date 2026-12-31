"""Contract tests for the ULTRON API-key setup helpers.

No PowerShell, no Windows, no real key: these tests pin the contract
of setup-*.bat + scripts/setup-*.ps1 (provider whitelist, env var
names, masked prompt, CRLF, no key echo, honest billing text) and
exercise a Python mirror of the pure env-merge logic documented in
scripts/setup-api-key.ps1 (Merge-UltronEnvLines /
Format-UltronEnvValue). The mirror is tied to the PowerShell source by
asserting the exact regex/format strings it relies on, so the two
cannot silently drift apart. On Windows the same pure functions can
also be tested directly by dot-sourcing setup-api-key.ps1.

Runs under unittest or pytest:

    python -m unittest discover -s scripts -p test_setup_helpers.py
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
SHARED = SCRIPTS / "setup-api-key.ps1"
GEMINI_WRAPPER = SCRIPTS / "setup-gemini.ps1"

# provider -> (bat file, env var, Settings display name, key source)
PROVIDERS = {
    "gemini": ("setup-gemini.bat", "GEMINI_API_KEY",
               "Google Gemini", "Google AI Studio"),
    "openai": ("setup-openai.bat", "OPENAI_API_KEY",
               "OpenAI", "platform.openai.com"),
    "claude": ("setup-claude.bat", "ANTHROPIC_API_KEY",
               "Anthropic Claude", "console.anthropic.com"),
    "openrouter": ("setup-openrouter.bat", "OPENROUTER_API_KEY",
                   "OpenRouter", "openrouter.ai"),
    "nvidia": ("setup-nvidia.bat", "NVIDIA_API_KEY",
               "NVIDIA", "build.nvidia.com"),
    "agentring": ("setup-agentring.bat", "AGENTRING_API_KEY",
                  "agentring", "agentring.io"),
}

# Honest-billing phrases each new helper must carry in its .bat text
# (visible even if PowerShell then fails) and in the shared .ps1 intro.
HONESTY = {
    "openai": ["ChatGPT Plus is NOT API access",
               "separate billing and costs money"],
    "claude": ["Claude Pro is NOT API access",
               "separate billing and costs money"],
    "openrouter": ["pay-as-you-go", "NOT pay for",
                   "costs money"],
}


def read_text(path):
    return path.read_bytes().decode("ascii")


def flat(text):
    """Collapse whitespace so wrapped echo/intro lines can be matched."""
    return re.sub(r"\s+", " ", text)


# --- Python mirror of the pure PowerShell logic ---------------------------
# Keep in sync with Format-UltronEnvValue / Merge-UltronEnvLines in
# setup-api-key.ps1; TestSharedScriptContract pins the source strings.

def format_env_value(plain_key):
    if re.fullmatch(r"[A-Za-z0-9._\-]+", plain_key):
        return plain_key
    return "'" + plain_key + "'"


def merge_env_lines(lines, env_name, value):
    pattern = re.compile(r"^\s*" + re.escape(env_name) + r"\s*=")
    updated, replaced = [], False
    for line in lines:
        if pattern.match(line):
            if not replaced:
                updated.append(f"{env_name}={value}")
                replaced = True
            # duplicate lines for this key are dropped
        else:
            updated.append(line)
    if not replaced:
        if updated and updated[-1] != "":
            updated.append("")
        updated.append(f"{env_name}={value}")
    return updated


class TestEnvMergeMirror(unittest.TestCase):
    def test_replace_in_place_preserves_everything_else(self):
        lines = ["# comment", "OPENAI_API_KEY=old", "",
                 "ULTRON_OPERATOR_MODE=ask", "GEMINI_API_KEY=keep-me"]
        self.assertEqual(
            merge_env_lines(lines, "OPENAI_API_KEY", "new"),
            ["# comment", "OPENAI_API_KEY=new", "",
             "ULTRON_OPERATOR_MODE=ask", "GEMINI_API_KEY=keep-me"])

    def test_duplicates_dropped_first_position_kept(self):
        lines = ["ANTHROPIC_API_KEY=one", "X=1",
                 "ANTHROPIC_API_KEY=two", "  ANTHROPIC_API_KEY = three"]
        self.assertEqual(
            merge_env_lines(lines, "ANTHROPIC_API_KEY", "new"),
            ["ANTHROPIC_API_KEY=new", "X=1"])

    def test_append_with_blank_separator(self):
        self.assertEqual(
            merge_env_lines(["X=1"], "OPENROUTER_API_KEY", "k"),
            ["X=1", "", "OPENROUTER_API_KEY=k"])

    def test_append_to_empty_and_blank_ended_files(self):
        self.assertEqual(merge_env_lines([], "GEMINI_API_KEY", "k"),
                         ["GEMINI_API_KEY=k"])
        self.assertEqual(
            merge_env_lines(["X=1", ""], "GEMINI_API_KEY", "k"),
            ["X=1", "", "GEMINI_API_KEY=k"])

    def test_commented_line_is_not_a_setting(self):
        lines = ["# GEMINI_API_KEY=example"]
        self.assertEqual(
            merge_env_lines(lines, "GEMINI_API_KEY", "k"),
            ["# GEMINI_API_KEY=example", "", "GEMINI_API_KEY=k"])

    def test_similar_names_untouched(self):
        lines = ["OPENAI_API_KEY_EXTRA=keep", "MY_OPENAI_API_KEY=keep"]
        result = merge_env_lines(lines, "OPENAI_API_KEY", "k")
        self.assertEqual(result[:2], lines)
        self.assertEqual(result[-1], "OPENAI_API_KEY=k")

    def test_format_value(self):
        self.assertEqual(format_env_value("sk-proj-AbC_123.x-y"),
                         "sk-proj-AbC_123.x-y")
        self.assertEqual(format_env_value("odd+key/with=chars"),
                         "'odd+key/with=chars'")


class TestBatHelpers(unittest.TestCase):
    def test_all_bats_exist_crlf_ascii_and_parentheses_safe(self):
        for provider, (bat, _env, _name, _src) in PROVIDERS.items():
            with self.subTest(provider=provider):
                data = (ROOT / bat).read_bytes()
                data.decode("ascii")  # ASCII only, no smart punctuation
                self.assertNotIn(b"\n", data.replace(b"\r\n", b""),
                                 "every line ending must be CRLF")
                text = data.decode("ascii")
                # Relative, quoted paths only: works from nested folders
                # with spaces/parentheses/commas in the path.
                self.assertIn('cd /d "%~dp0"', text)
                self.assertNotRegex(text, r"[A-Za-z]:\\")
                self.assertIn("pause", text)
                self.assertIn("exit /b %EXIT_CODE%", text)
                self.assertIn("Do not paste the key into chat or "
                              "screenshots.", flat(text))
                self.assertIn(r"backend\.env", text)

    def test_new_bats_call_shared_script_with_whitelisted_provider(self):
        for provider in ("openai", "claude", "openrouter"):
            bat = PROVIDERS[provider][0]
            with self.subTest(provider=provider):
                text = read_text(ROOT / bat)
                self.assertIn(
                    '-File "scripts\\setup-api-key.ps1" '
                    f"-Provider {provider}", text)
                self.assertIn("-NoProfile -ExecutionPolicy Bypass", text)

    def test_gemini_bat_entry_unchanged(self):
        # Gemini keeps its original entry point; the wrapper delegates.
        text = read_text(ROOT / "setup-gemini.bat")
        self.assertIn('-File "scripts\\setup-gemini.ps1"', text)
        self.assertIn("ULTRON - Gemini cloud Operator setup", text)
        wrapper = read_text(GEMINI_WRAPPER)
        self.assertIn("'setup-api-key.ps1') -Provider gemini", wrapper)
        self.assertIn("Join-Path $PSScriptRoot", wrapper)
        # No duplicated setup logic in the wrapper.
        self.assertNotIn("Read-Host", wrapper)
        self.assertNotIn(".env", wrapper.replace("setup-api-key", ""))

    def test_new_bat_honesty_and_key_source_text(self):
        for provider, phrases in HONESTY.items():
            bat, _env, _name, source = PROVIDERS[provider]
            with self.subTest(provider=provider):
                text = flat(read_text(ROOT / bat))
                self.assertIn(source, text)
                for phrase in phrases:
                    self.assertIn(phrase, text)
                # No-cost alternatives named in every paid helper.
                self.assertIn("Gemini free tier", text)
                self.assertIn("setup-gemini.bat", text)
                self.assertIn("local ULTRON Brain", text)
                self.assertIn("no key at all", text)

    def test_bats_never_echo_a_key(self):
        for bat, _env, _name, _src in PROVIDERS.values():
            text = read_text(ROOT / bat)
            for line in text.splitlines():
                if line.strip().lower().startswith("echo"):
                    self.assertNotRegex(
                        line, r"%(KEY|API|TOKEN|SECRET)",
                        f"echo must not print a key variable: {line}")


class TestSharedScriptContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = read_text(SHARED)
        cls.flat = flat(cls.text)

    def test_crlf_ascii(self):
        data = SHARED.read_bytes()
        data.decode("ascii")
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))
        data = GEMINI_WRAPPER.read_bytes()
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))

    def test_provider_whitelist_is_exact(self):
        match = re.search(r"\[ValidateSet\(([^)]*)\)\]", self.text)
        self.assertIsNotNone(match)
        listed = re.findall(r"'([a-z]+)'", match.group(1))
        self.assertEqual(listed,
                         ["gemini", "openai", "claude", "openrouter",
                          "nvidia", "agentring"])
        self.assertIn("[Parameter(Mandatory = $true)]", self.text)

    def test_env_var_mapping(self):
        for provider, (_bat, env, _name, _src) in PROVIDERS.items():
            with self.subTest(provider=provider):
                # provider case block maps to its env var
                block = re.search(
                    r"'" + provider + r"' \{(.*?)EnvName = '([A-Z_]+)'",
                    self.text, re.DOTALL)
                self.assertIsNotNone(block, provider)
                self.assertEqual(block.group(2), env)

    def test_masked_prompt_and_secret_hygiene(self):
        self.assertIn("Read-Host $config.Prompt -AsSecureString",
                      self.text)
        self.assertIn("SecureStringToBSTR", self.text)
        self.assertIn("ZeroFreeBSTR", self.text)
        self.assertIn("$secureKey.Dispose()", self.text)
        # No output statement may reference the key material.
        for line in self.text.splitlines():
            if "Write-Host" in line or "Write-Output" in line:
                self.assertNotRegex(
                    line, r"\$(plainKey|value|secureKey)\b",
                    f"output must not print the key: {line}")
        # No logging / extra file writes of any kind.
        for forbidden in ("Out-File", "Add-Content", "Set-Content",
                          "Start-Transcript", "Tee-Object"):
            self.assertNotIn(forbidden, self.text)
        # Validation rejects pasted non-keys without echoing them.
        self.assertIn(r"if ($plainKey -match '\s')", self.text)
        self.assertIn("Contains(\"'\")", self.text)

    def test_env_file_handling(self):
        # Paths derived from the script location (parentheses-safe),
        # literal-path access, .env.example fallback, UTF-8 no BOM,
        # explicit CRLF write.
        self.assertIn("$root = Split-Path -Parent $PSScriptRoot",
                      self.text)
        self.assertIn("Join-Path $backendDir '.env'", self.text)
        self.assertIn("Join-Path $backendDir '.env.example'", self.text)
        self.assertIn("Copy-Item -LiteralPath $examplePath "
                      "-Destination $envPath", self.text)
        self.assertIn("UTF8Encoding($false)", self.text)
        self.assertIn(r'($updated -join "`r`n") + "`r`n"', self.text)
        self.assertIn("[System.IO.File]::ReadAllLines($envPath)",
                      self.text)

    def test_merge_logic_matches_python_mirror(self):
        # Pin the exact source strings the mirror above implements.
        self.assertIn("function Merge-UltronEnvLines", self.text)
        self.assertIn("function Format-UltronEnvValue", self.text)
        self.assertIn(
            r"$pattern = '^\s*' + [regex]::Escape($EnvName) + '\s*='",
            self.text)
        self.assertIn(r"if ($PlainKey -match '^[A-Za-z0-9._\-]+$')",
                      self.text)
        self.assertIn('return "\'" + $PlainKey + "\'"', self.text)
        self.assertIn("$replaced = $false", self.text)
        self.assertIn("return ,$updated.ToArray()", self.text)
        # Dot-source guard keeps the pure functions testable.
        self.assertIn("if ($MyInvocation.InvocationName -eq '.')",
                      self.text)

    def test_gemini_messages_preserved_verbatim(self):
        for phrase in (
            "ULTRON - Gemini cloud Operator setup",
            "Gemini Premium and the Gemini API are separate, Sir.",
            "Create a free API key in Google AI Studio",
            "Paste your Gemini API key (hidden)",
            "Set Operator provider to Google Gemini, then Save settings.",
            "Press Test Operator provider.",
            "screenshot is sent to Google for planning",
        ):
            self.assertIn(phrase, self.flat)

    def test_each_provider_text_source_honesty_next_steps(self):
        for provider, (bat, env, settings_name, source) in \
                PROVIDERS.items():
            with self.subTest(provider=provider):
                self.assertIn(source, self.flat)
                self.assertIn(bat, self.text)
                self.assertIn(settings_name, self.flat)
                self.assertIn(f"Paste your", self.text)
        # Same honesty in the shared script's intro lines (wording
        # differs slightly from the .bat text, meaning must not).
        self.assertIn("ChatGPT Plus does NOT include API access",
                      self.flat)
        self.assertIn("Claude Pro does NOT include API access",
                      self.flat)
        self.assertIn("billing and costs money per use", self.flat)
        self.assertIn("OpenRouter is pay-as-you-go", self.flat)
        self.assertIn("credits and costs money", self.flat)
        self.assertIn("NOT pay for OpenRouter", self.flat)
        self.assertIn("Gemini free tier (setup-gemini.bat)", self.flat)
        self.assertIn("local ULTRON Brain, which needs no key at all",
                      self.flat)
        self.assertIn(
            "Never paste the key into chat or screenshots.", self.flat)
        # Plain-language next steps: restart, Settings, Save, Test.
        self.assertIn("Close the ULTRON Backend window", self.flat)
        self.assertIn("start-ultron-app.bat", self.flat)
        self.assertIn("Open Settings.", self.flat)
        self.assertIn("Save settings", self.flat)
        self.assertIn("Test Chat provider or Test Operator provider",
                      self.flat)

    def test_no_real_looking_key_anywhere(self):
        paths = [SHARED, GEMINI_WRAPPER] + \
            [ROOT / bat for bat, *_ in PROVIDERS.values()]
        pattern = re.compile(
            r"(sk-(proj-|ant-|or-)?[A-Za-z0-9_\-]{16,}"
            r"|AIza[0-9A-Za-z_\-]{20,})")
        for path in paths:
            self.assertIsNone(pattern.search(read_text(path)),
                              f"real-looking key in {path.name}")


if __name__ == "__main__":
    unittest.main()
