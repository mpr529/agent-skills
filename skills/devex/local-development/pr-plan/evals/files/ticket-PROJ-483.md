# PROJ-483: Typo in 502 error message

**Type:** Bug | **Priority:** Low | **Repo:** hookrelay

When the downstream API returns a 5xx, hookrelay answers 502 with the description
"downstream recieved the hook but failed". "recieved" should be "received". Fix the typo and add a
test that checks the message.
