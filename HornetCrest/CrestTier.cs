namespace HornetCrest;

/// <summary>
/// Which of the game's own three Hunter tiers the player is wearing.
///
/// The crest is one of the game's crests (Hunter / Hunter_v2 / Hunter_v3), so every decision in
/// this mod starts by asking which tier that is. The tier is the permanent half of the design: it
/// decides the HUD base, which abilities exist and which skill slots are open. It only ever moves
/// forward when the crest itself is upgraded.
/// </summary>
internal enum CrestTier
{
    /// <summary>None of the three tiers is worn.</summary>
    None = 0,

    /// <summary>Hunter. 利刃: Wanderer moves and speed, Reaper reach, three red slots.</summary>
    Blade = 1,

    /// <summary>Hunter_v2. 追猎: adds the sword wave, the first combo tier and one silk slot.</summary>
    Hunt = 2,

    /// <summary>Hunter_v3. 织狱: adds the full combo, fury, the witch counter and the last silk slot.</summary>
    Weave = 3,
}

/// <summary>
/// Reads the worn tier out of the save and answers what that tier grants.
///
/// Nothing here caches: the equipped crest can change at any moment (a swap in the inventory, an
/// upgrade, a save load), so every question is answered from PlayerData on the spot. The answers
/// are deliberately capability-shaped - callers ask "does this tier have the sword wave", not
/// "which tier is it" - so a tier change cannot leave a stale branch behind at a call site.
/// </summary>
internal static class CrestTiers
{
    /// <summary>The three crest ids this mod takes over.</summary>
    internal static CrestTier? DiagnosticTier;
    internal const string BladeId = "Hunter";
    internal const string HuntId = "Hunter_v2";
    internal const string WeaveId = "Hunter_v3";

    /// <summary>The tier currently worn, or <see cref="CrestTier.None"/>.</summary>
    internal static CrestTier Current
    {
        get
        {
            try
            {
                return DiagnosticTier ?? FromId(PlayerData.instance?.CurrentCrestID);
            }
            catch
            {
                return CrestTier.None;
            }
        }
    }

    /// <summary>Maps a crest id to its tier.</summary>
    internal static CrestTier FromId(string? id)
    {
        switch (id)
        {
            case BladeId:
                return CrestTier.Blade;
            case HuntId:
                return CrestTier.Hunt;
            case WeaveId:
                return CrestTier.Weave;
            default:
                return CrestTier.None;
        }
    }

    /// <summary>The crest id for a tier; empty for <see cref="CrestTier.None"/>.</summary>
    internal static string IdOf(CrestTier tier)
    {
        switch (tier)
        {
            case CrestTier.Blade:
                return BladeId;
            case CrestTier.Hunt:
                return HuntId;
            case CrestTier.Weave:
                return WeaveId;
            default:
                return string.Empty;
        }
    }

    /// <summary>True while any of the three tiers is worn.</summary>
    internal static bool IsWorn => Current != CrestTier.None;

    /// <summary>True when the worn tier is at least <paramref name="tier"/>.</summary>
    internal static bool AtLeast(CrestTier tier) => Current >= tier;

    // ---------------------------------------------------------------- abilities

    /// <summary>Reaper attack reach. 阶段一 onwards.</summary>
    internal static bool HasReaperReach => CrestInheritance.Has("Reaper");

    /// <summary>The Shaman's flying wave on every swing. 阶段二 onwards.</summary>
    internal static bool HasSwordQi => CrestInheritance.Has("Spell");

    /// <summary>The combo damage multiplier. 阶段二 onwards; 阶段一 shows the meter but adds no damage.</summary>
    internal static bool HasComboDamage => AtLeast(CrestTier.Hunt);

    /// <summary>Reaper silk payout on bind. 阶段二 onwards.</summary>
    internal static bool HasReaperSilk => CrestInheritance.Has("Reaper");

    /// <summary>Beast fury on bind. 阶段三.</summary>
    internal static bool HasFury => CrestInheritance.Has("Warrior");

    /// <summary>The Witch's root counter on bind. 阶段三.</summary>
    internal static bool HasWitchCounter => CrestInheritance.Has("Witch");

    /// <summary>The full combo ladder and its full-tier effect. 阶段三.</summary>
    internal static bool HasFullCombo => AtLeast(CrestTier.Weave);

    // ------------------------------------------------------------------- slots

    /// <summary>Silk skill slot bound to Up. Opens at 阶段二.</summary>
    internal static bool SkillUpUnlocked => AtLeast(CrestTier.Hunt);

    /// <summary>Silk skill slot bound to Down. Opens at 阶段三.</summary>
    internal static bool SkillDownUnlocked => AtLeast(CrestTier.Weave);

    /// <summary>How many combo tiers the current permanent tier can show: 4, or 8 at 阶段三.</summary>
    internal static int ComboTierCap => AtLeast(CrestTier.Weave) ? ComboStages.FullTierCount : (AtLeast(CrestTier.Hunt) ? ComboStages.InitialTierCount : 0);

    // -------------------------------------------------------- blue and yellow

    /// <summary>
    /// Whether a tool colour's effect is carried innately at the worn tier.
    ///
    /// 阶段一 only reaches the yellow tools the player already owns; 阶段二 adds the owned blue
    /// ones; 阶段三 carries every blue and yellow effect. Owning is read from the tool's own
    /// unlocked state, and nothing here writes that state back - unlocking a tool for its effect
    /// would hand over collection progress the player has not earned.
    /// </summary>
    internal static bool GrantsInnateColor(ToolItemType type)
    {
        switch (type)
        {
            case ToolItemType.Yellow:
                return IsWorn;
            case ToolItemType.Blue:
                return AtLeast(CrestTier.Hunt);
            default:
                return false;
        }
    }

    /// <summary>
    /// Whether the tier hands out effects for tools the player does not own yet. Only 阶段三 does;
    /// below that an unowned tool keeps its effect switched off.
    /// </summary>
    internal static bool GrantsUnownedTools => AtLeast(CrestTier.Weave);

    /// <summary>One-line report of the tier and everything it currently grants.</summary>
    internal static string Describe()
    {
        return $"tier={Current} worn={IsWorn} " +
               $"reach={HasReaperReach} qi={HasSwordQi} comboDmg={HasComboDamage} reaperSilk={HasReaperSilk} " +
               $"fury={HasFury} witch={HasWitchCounter} fullCombo={HasFullCombo} " +
               $"skillUp={SkillUpUnlocked} skillDown={SkillDownUnlocked} comboCap={ComboTierCap} " +
               $"innateUnowned={GrantsUnownedTools}";
    }
}
