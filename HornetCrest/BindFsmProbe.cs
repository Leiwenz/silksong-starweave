using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Text;
using HutongGames.PlayMaker;

namespace HornetCrest;

/// <summary>
/// Dumps the PlayMaker states that gate binding, so the reason binding can happen without enough
/// silk can be read rather than guessed. States are picked out by the actions they contain: the one
/// that spends silk, and the one that reports "BIND FAILED NOT ENOUGH".
/// </summary>
internal static class BindFsmProbe
{
    internal static string Describe()
    {
        var sb = new StringBuilder();
        var fsms = UnityEngine.Object.FindObjectsOfType<PlayMakerFSM>(true)
            .Where(f => f != null && f.Fsm != null)
            .ToArray();

        sb.AppendLine($"scanning {fsms.Length} PlayMakerFSMs for bind gating");

        foreach (var fsm in fsms)
        {
            var states = SafeStates(fsm);
            if (states == null)
            {
                continue;
            }

            foreach (var state in states)
            {
                if (state?.Actions == null)
                {
                    continue;
                }

                var interesting = state.Actions.Any(a => a != null && IsInteresting(a));
                if (!interesting)
                {
                    continue;
                }

                sb.AppendLine();
                sb.AppendLine($"=== {EvolveProbe.PathOf(fsm.gameObject)} :: FSM '{fsm.name}' state '{state.Name}' ===");
                foreach (var action in state.Actions)
                {
                    if (action == null)
                    {
                        continue;
                    }

                    sb.AppendLine($"  - {action.GetType().Name}{Fields(action)}");
                }
            }
        }

        return sb.ToString();
    }

    internal static string DescribeHero()
    {
        var hero = HeroController.instance;
        if (hero == null) return "no hero";
        var sb = new StringBuilder();
        foreach (var fsm in hero.GetComponentsInChildren<PlayMakerFSM>(true))
        {
            sb.AppendLine($"FSM {EvolveProbe.PathOf(fsm.gameObject)} :: {fsm.FsmName}");
            foreach (var v in fsm.FsmVariables.GetAllNamedVariables()) sb.AppendLine($"VAR {v.Name}={Describe(v.RawValue)}");
            foreach (var state in fsm.FsmStates)
            {
                sb.AppendLine($"STATE {state.Name} => {string.Join("; ", state.Transitions.Select(t => t.EventName + "->" + t.ToState))}");
                foreach (var a in state.Actions) sb.AppendLine("  " + a.GetType().Name + Fields(a));
            }
        }
        foreach (var group in hero.configs)
        {
            sb.AppendLine($"CONFIG {group.Config.name} root={group.ActiveRoot?.name} charge={group.ChargeSlash?.name}");
            foreach (var f in typeof(HeroControllerConfig).GetFields(BindingFlags.Instance|BindingFlags.NonPublic))
                sb.AppendLine($"  {f.Name}={f.GetValue(group.Config)}");
        }
        return sb.ToString();
    }

    private static bool IsInteresting(FsmStateAction action)
    {
        var name = action.GetType().Name;
        return name.IndexOf("Silk", StringComparison.OrdinalIgnoreCase) >= 0
               || name.IndexOf("Bind", StringComparison.OrdinalIgnoreCase) >= 0
               || name.IndexOf("Tool", StringComparison.OrdinalIgnoreCase) >= 0
               || name.IndexOf("IntCompare", StringComparison.OrdinalIgnoreCase) >= 0
               || name.IndexOf("FloatCompare", StringComparison.OrdinalIgnoreCase) >= 0;
    }

    private static FsmState[]? SafeStates(PlayMakerFSM fsm)
    {
        try
        {
            return fsm.FsmStates;
        }
        catch
        {
            return null;
        }
    }

    /// <summary>
    /// Reads the live bind gating variables off the hero's FSM. "Bind Unbound" short-circuits the
    /// silk check and "Current Silk Cost" is what the actual deduction uses, so both are printed
    /// together - a free bind shows up as unbound=true with a cost of zero.
    /// </summary>
    internal static string DescribeLive()
    {
        var hero = HeroController.instance;
        if (hero == null)
        {
            return "no hero";
        }

        var wanted = new[]
        {
            "Bind Unbound", "Bind Locked", "Is Witch Equipped", "Current Silk Cost",
            "Silk Cost", "Silk Cost Witch", "Bind Amount", "Used Reserve Bind", "Can Bind Time",
        };

        var lines = new List<string>();
        foreach (var fsm in hero.GetComponents<PlayMakerFSM>())
        {
            if (fsm == null || fsm.Fsm == null)
            {
                continue;
            }

            var found = new List<string>();
            foreach (var name in wanted)
            {
                var variable = fsm.Fsm.Variables?.GetVariable(name);
                if (variable != null)
                {
                    found.Add($"{name}={Describe(variable.RawValue) ?? "<unset>"}");
                }
            }

            if (found.Count > 0)
            {
                lines.Add($"'{fsm.name}': {string.Join(" ", found)}");
            }
        }

        return lines.Count == 0
            ? "no bind variables found on the hero's FSMs"
            : string.Join(" | ", lines);
    }

    /// <summary>Renders an action's own fields, which is where the compared value and target live.</summary>
    private static string Fields(FsmStateAction action)
    {
        var parts = new List<string>();
        foreach (var field in action.GetType().GetFields(BindingFlags.Public | BindingFlags.Instance))
        {
            var value = Describe(field.GetValue(action));
            if (value != null)
            {
                parts.Add($"{field.Name}={value}");
            }
        }

        return parts.Count == 0 ? string.Empty : " { " + string.Join(", ", parts) + " }";
    }

    private static string? Describe(object? value)
    {
        switch (value)
        {
            case null:
                return null;
            case FsmEvent fsmEvent:
                return $"event:'{fsmEvent.Name}'";
            case FsmObject obj:
                return obj.Value == null
                    ? "obj:<null>"
                    : $"obj:{(obj.Value as UnityEngine.Object)?.name ?? obj.Value.ToString()}";
            case FsmGameObject go:
                return go.Value == null ? "go:<null>" : $"go:{EvolveProbe.PathOf(go.Value)}";
            case NamedVariable variable:
                // FsmBool / FsmInt / FsmFloat / FsmString and friends all land here; the concrete
                // type is printed so the field's meaning is still readable.
                var kind = variable.GetType().Name.Replace("Fsm", string.Empty);
                var raw = variable.RawValue is string text ? $"'{text}'" : variable.RawValue?.ToString();
                return $"{kind}:{variable.Name}={raw ?? "<unset>"}";
            case bool or int or float or string or Enum:
                return value.ToString();
            default:
                return null;
        }
    }
}
