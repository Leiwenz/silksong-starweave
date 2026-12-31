using System;
using System.IO;
using System.Text;

namespace HornetCrest;

/// <summary>Shared file logger. Everything the mod does lands in dump\command-log.txt.</summary>
internal static class Plugin
{
    public static readonly string WorkDir = Path.Combine(BepInEx.Paths.ConfigPath, "HornetCrest");
    internal static bool DiagnosticsEnabled;
    public static readonly string DumpDir = Path.Combine(WorkDir, "dump");
    public static readonly string ShotDir = Path.Combine(WorkDir, "shots");

    private static readonly string LogPath = Path.Combine(DumpDir, "command-log.txt");
    private static readonly object Gate = new();

    public static void Log(string message)
    {
        try
        {
            lock (Gate)
            {
                Directory.CreateDirectory(DumpDir);
                if (File.Exists(LogPath) && new FileInfo(LogPath).Length > 2 * 1024 * 1024)
                {
                    var previous = LogPath + ".previous";
                    if (File.Exists(previous)) File.Delete(previous);
                    File.Move(LogPath, previous);
                }
                File.AppendAllText(
                    LogPath,
                    $"[{DateTime.Now:HH:mm:ss}] {message}{Environment.NewLine}",
                    new UTF8Encoding(false));
            }
        }
        catch
        {
            // logging must never take the game down
        }
    }

    public static void LogError(string message) => Log("ERROR " + message);
}
