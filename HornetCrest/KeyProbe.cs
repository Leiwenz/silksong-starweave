using System.Collections;
using System.Collections.Generic;
using UnityEngine;

namespace HornetCrest;

/// <summary>
/// Works out which keyboard API actually delivers keys to this build. The game ships both InControl
/// and the new Input System, and the plugin's GameObject does not receive Unity's OnGUI events, so
/// the only way to know is to ask each API directly and watch for a real key press.
/// </summary>
internal static class KeyProbe
{
    internal static string Describe()
    {
        var lines = new List<string>();

        // New Input System. Every access is guarded separately: in this build the package is
        // present but its backend is not active, and some of these members throw rather than
        // return null, so the report has to say which step failed.
        try
        {
            var keyboard = UnityEngine.InputSystem.Keyboard.current;
            if (keyboard == null)
            {
                lines.Add("InputSystem.Keyboard.current = <null> (backend not active in this build)");
            }
            else
            {
                lines.Add($"InputSystem.Keyboard.current = '{keyboard.name}' deviceId={keyboard.deviceId} " +
                          $"added={keyboard.added}");
                try
                {
                    var pressed = new List<string>();
                    foreach (var control in keyboard.allKeys)
                    {
                        if (control != null && control.isPressed)
                        {
                            pressed.Add(control.keyCode.ToString());
                        }
                    }

                    lines.Add($"  pressed=[{(pressed.Count == 0 ? "-" : string.Join(",", pressed))}]");
                }
                catch (System.Exception e)
                {
                    lines.Add($"  allKeys threw {e.GetType().Name}");
                }
            }
        }
        catch (System.Exception e)
        {
            lines.Add($"InputSystem.Keyboard.current threw {e.GetType().Name}: {e.Message}");
        }

        try
        {
            var devices = UnityEngine.InputSystem.InputSystem.devices;
            var names = new List<string>();
            foreach (var device in devices)
            {
                names.Add(device == null ? "<null>" : device.displayName);
            }

            lines.Add($"InputSystem.devices = [{string.Join(", ", names)}]");
        }
        catch (System.Exception e)
        {
            lines.Add($"InputSystem.devices threw {e.GetType().Name}: {e.Message}");
        }

        // Legacy Input Manager
        try
        {
            lines.Add($"legacy Input.anyKey={Input.anyKey} anyKeyDown={Input.anyKeyDown} " +
                      $"F8={Input.GetKey(KeyCode.F8)} F9={Input.GetKey(KeyCode.F9)} " +
                      $"inputString='{Input.inputString}'");
        }
        catch (System.Exception e)
        {
            lines.Add($"legacy Input probe threw {e.GetType().Name}: {e.Message}");
        }

        // InControl, which is what the game's own rebinding layer sits on.
        try
        {
            var device = InControl.InputManager.ActiveDevice;
            if (device == null)
            {
                lines.Add("InControl.InputManager.ActiveDevice = <null>");
            }
            else
            {
                lines.Add($"InControl ActiveDevice='{device.Name}' (type {device.DeviceClass}) " +
                          $"AnyButtonIsPressed={device.AnyButtonIsPressed} " +
                          $"AnyKeyIsPressed={InControl.InputManager.AnyKeyIsPressed}");
            }

            lines.Add($"InControl devices = [{string.Join(", ", System.Linq.Enumerable.Select(
                InControl.InputManager.Devices, d => d.Name))}]");
        }
        catch (System.Exception e)
        {
            lines.Add($"InControl probe threw {e.GetType().Name}: {e.Message}");
        }

        return string.Join("\n", lines);
    }

    /// <summary>Watches every API for a while and logs whatever it sees, so a real press shows up.</summary>
    internal static IEnumerator Watch(float seconds)
    {
        Plugin.Log("keyprobe: watching for key presses, press a few keys now");
        var seen = new HashSet<string>();
        var until = Time.realtimeSinceStartup + seconds;

        while (Time.realtimeSinceStartup < until)
        {
            yield return new WaitForEndOfFrame();

            try
            {
                var keyboard = UnityEngine.InputSystem.Keyboard.current;
                if (keyboard != null)
                {
                    foreach (var control in keyboard.allKeys)
                    {
                        if (control != null && control.wasPressedThisFrame && seen.Add("new:" + control.keyCode))
                        {
                            Plugin.Log($"keyprobe: new Input System saw {control.keyCode}");
                        }
                    }
                }
            }
            catch (System.Exception e)
            {
                if (seen.Add("newerr"))
                {
                    Plugin.Log($"keyprobe: new Input System watch threw {e.GetType().Name}: {e.Message}");
                }
            }

            try
            {
                if (Input.anyKeyDown && seen.Add("legacy:" + Input.inputString))
                {
                    Plugin.Log($"keyprobe: legacy Input saw anyKeyDown inputString='{Input.inputString}'");
                }
            }
            catch (System.Exception e)
            {
                if (seen.Add("legacyerr"))
                {
                    Plugin.Log($"keyprobe: legacy watch threw {e.GetType().Name}: {e.Message}");
                }
            }
        }

        Plugin.Log($"keyprobe: watch finished, {seen.Count} distinct press(es) seen");
    }
}
