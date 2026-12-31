// LIBERATOR+.exe: starts the app window without a console. The app itself lives in the folder next to this file.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("LIBERATOR+")]
[assembly: AssemblyProduct("LIBERATOR+")]
[assembly: AssemblyCompany("sonicsystems")]
[assembly: AssemblyVersion("1.0.0.0")]

static class Launcher
{
    [STAThread]
    static int Main()
    {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string python = Path.Combine(root, @".venv\Scripts\pythonw.exe");
        try
        {
            if (!File.Exists(python))
            {
                string install = Path.Combine(root, "install.bat");
                if (!File.Exists(install))
                    return Fail("LIBERATOR+.exe has to stay in its own folder.\n\nTo start it from somewhere else, make a shortcut to it.");
                if (MessageBox.Show("LIBERATOR+ is not installed on this computer yet.\n\nInstall it now? This downloads about 5 gb, once. Models from an older LIBERATOR in a folder next to this one are reused.",
                        "LIBERATOR+", MessageBoxButtons.YesNo) != DialogResult.Yes) return 1;
                using (Process p = Process.Start(new ProcessStartInfo(install) { WorkingDirectory = root, UseShellExecute = true }))
                    p.WaitForExit();
                if (!File.Exists(python)) return Fail("The installation did not finish.");
            }
            ProcessStartInfo info = new ProcessStartInfo(python, "-m liberator.desktop") { WorkingDirectory = root, UseShellExecute = false };
            using (Process p = Process.Start(info))
                if (p.WaitForExit(8000) && p.ExitCode != 0)
                    return Fail("LIBERATOR+ could not start.\n\nDetails are in outputs\\liberator.log.");
            return 0;
        }
        catch (Exception e) { return Fail("LIBERATOR+ could not start.\n\n" + e.Message); }
    }

    static int Fail(string text)
    {
        MessageBox.Show(text, "LIBERATOR+", MessageBoxButtons.OK, MessageBoxIcon.Error);
        return 1;
    }
}
