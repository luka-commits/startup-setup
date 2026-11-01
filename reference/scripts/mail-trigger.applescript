-- Installed by inbox-install, which replaces this workspace placeholder.
-- The rule supplies messages only to satisfy Mail's handler signature.
-- No message, sender, subject or body is read or inserted into a command.
property workspaceRoot : "__WORKSPACE_ROOT__"
property pythonExecutable : "__PYTHON_EXECUTABLE__"

using terms from application "Mail"
    on perform mail action with messages theMessages for rule theRule
        set runnerPath to workspaceRoot & "/reference/scripts/inbox-run"
        set runnerCommand to quoted form of pythonExecutable & " -I " & quoted form of runnerPath
        set hostStatus to do shell script (runnerCommand & " --check-host")
        if hostStatus is not "runner host" then return hostStatus
        do shell script (runnerCommand & " --trigger mail >/dev/null 2>&1 &")
        return
    end perform mail action with messages
end using terms from
