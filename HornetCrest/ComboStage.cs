using UnityEngine;

namespace HornetCrest;

/// <summary>
/// The temporary half of the design: how far the combo has grown right now.
///
/// The permanent tier (<see cref="CrestTiers"/>) decides what exists; this decides how much of it
/// is currently charged. Two numbers carry it: the tier the combo has reached (0..8) and how many
/// valid hits have landed inside that tier. Damage taken steps the tier back by exactly one; it
/// never clears the whole meter and it never touches the permanent tier.
///
/// The eight tiers and their frame boundaries are read straight out of the approved HUD mapping
/// (combo_group_count = 8, nine end_indices). Tier 0 is the un-grown base, so the tables below have
/// nine entries: index 0 for "nothing grown yet", 1..8 for the eight structure tiers.
/// </summary>
internal static class ComboStages
{
    /// <summary>Structure tiers the final tier can show.</summary>
    internal static event System.Action<int>? Damaged;
    internal static event System.Action? Cleared;
    internal const int FullTierCount = 8;

    /// <summary>Structure tiers the earlier two tiers can show.</summary>
    internal const int InitialTierCount = 4;

    /// <summary>
    /// Frame index inside the 96-frame silk-mother growth recording for each combo tier. Nine
    /// values: index 0 is the un-grown base and 1..8 are the approved end_indices.
    /// </summary>
    internal static readonly int[] EndFrameIndices = { 19, 30, 40, 46, 68, 78, 83, 89, 95 };

    /// <summary>
    /// Combo damage multiplier per tier. Index 0 is the un-charged state. This ladder is the
    /// proposal carried in the handover; it replaces the vanilla cap rather than stacking on it.
    /// </summary>
    internal static readonly float[] Multipliers =
    {
        1.00f,
        1.30f,
        1.50f,
        1.70f,
        1.90f,
        2.10f,
        2.30f,
        2.50f,
        2.70f,
    };

    /// <summary>
    /// Valid hits needed to fill one tier. The handover carries 6 as a proposal rather than a
    /// settled number, so it stays settable from the plugin config.
    /// </summary>
    internal static int HitsPerTier = 6;

    /// <summary>The charge currently carried over into the next tier.</summary>
    internal static int Progress { get; private set; }

    /// <summary>How many structure tiers the combo has reached right now.</summary>
    internal static int Stage { get; private set; }

    /// <summary>The highest tier the worn permanent tier can reach.</summary>
    internal static int Cap => CrestTiers.ComboTierCap;

    /// <summary>Multiplier for the current charge; 1.0 while nothing is charged.</summary>
    internal static float CurrentMultiplier => Multipliers[Mathf.Clamp(Stage, 0, FullTierCount)];

    /// <summary>
    /// Threshold handed to the game's own combo branches. The game asks "has the meter reached the
    /// combo threshold"; every branch is replaced with our multiplier anyway, so the threshold only
    /// has to be low enough that the branch fires while a tier is charged.
    /// </summary>
    internal static int ThresholdForBranch => 1;

    /// <summary>Frame of the growth recording that shows the current tier.</summary>
    internal static int GrowthFrameIndex => EndFrameIndices[Mathf.Clamp(Stage, 0, FullTierCount)];

    /// <summary>Hits that have landed since the current tier started, for the readout.</summary>
    internal static int HitsInTier => Progress;

    /// <summary>How much of the current tier is filled, 0..1.</summary>
    internal static float TierFill => HitsPerTier <= 0 ? 0f : Mathf.Clamp01((float)Progress / HitsPerTier);

    internal static void RestoreDiagnosticState(int stage, int progress)
    {
        Stage = Mathf.Clamp(stage, 0, Cap);
        Progress = Mathf.Clamp(progress, 0, HitsPerTier);
        Cleared?.Invoke();
        PushMeter(HeroController.instance);
    }

    /// <summary>Clears the combo. Used on unequip and on a fresh save load.</summary>
    internal static void Clear()
    {
        Stage = 0;
        Progress = 0;
        Cleared?.Invoke();
    }

    /// <summary>
    /// Registers one valid hit. Called for every hit the game accepts as a nail hit on an enemy
    /// that yields silk; the tier only advances while there is a tier left to reach.
    /// </summary>
    internal static void RegisterHit()
    {
        if (!CrestTiers.IsWorn)
        {
            return;
        }

        var cap = Cap;
        if (cap <= 0) { Stage = Progress = 0; return; }
        if (Stage >= cap)
        {
            // Fully charged: keep the meter parked at the top instead of counting into nothing.
            Progress = HitsPerTier;
            return;
        }

        Progress++;
        if (HitsPerTier > 0 && Progress >= HitsPerTier)
        {
            Progress = 0;
            Stage++;
        }
    }

    /// <summary>
    /// Registers one damage event. A single hit costs exactly one tier; the tiers already banked
    /// stay, and the permanent tier is never touched here.
    /// </summary>
    /// <returns>True when a tier was actually lost.</returns>
    internal static bool RegisterDamage()
    {
        if (Stage <= 0)
        {
            Progress = 0;
            return false;
        }

        var lost = Stage;
        Stage--;
        Progress = 0;

        // A tier cap can shrink under the combo (switching to a lower crest), so clamp on the way out.
        var cap = Cap;
        if (Stage > cap)
        {
            Stage = cap;
        }

        Damaged?.Invoke(lost);
        return true;
    }

    /// <summary>
    /// Mirrors the charge into the game's own meter. The game's damage code only consults the combo
    /// multiplier while <c>CurrentMeterHits &gt; 0</c>, so the meter has to say what we mean even
    /// though the counting itself is ours.
    /// </summary>
    internal static void PushMeter(HeroController? hero)
    {
        if (hero == null)
        {
            return;
        }

        try
        {
            var state = hero.hunterUpgState;
            state.CurrentMeterHits = CrestTiers.IsWorn ? (Stage * HitsPerTier) + Progress : 0;
            hero.hunterUpgState = state;
        }
        catch
        {
            // Reading the hero's state can fail while the hero is being rebuilt; the next push
            // will land.
        }
    }

    /// <summary>One-line state report for the log.</summary>
    internal static string Describe()
    {
        return $"combo stage={Stage}/{Cap} progress={Progress}/{HitsPerTier} " +
               $"mult=x{CurrentMultiplier:0.00} growthFrame={GrowthFrameIndex}";
    }
}
