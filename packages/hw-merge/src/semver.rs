//! Hardware SemVer classification for Vajra-Dhīr EDA (`hgit` / `S2.05.a`).

use serde::{Deserialize, Serialize};
use std::fmt;

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
pub struct HwSemVer {
    pub major: u32,
    pub minor: u32,
    pub patch: u32,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum BumpLevel {
    None,
    Patch,
    Minor,
    Major,
}

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct HwChangeFlags {
    pub pinout_or_interface_changed: bool,
    pub outline_or_mount_changed: bool,
    pub copper_or_fab_respin_required: bool,
    pub non_breaking_feature_added: bool,
    pub docs_or_silkscreen_only: bool,
}

#[must_use]
pub fn classify_hw_bump(flags: HwChangeFlags) -> BumpLevel {
    if flags.pinout_or_interface_changed
        || flags.outline_or_mount_changed
        || flags.copper_or_fab_respin_required
    {
        BumpLevel::Major
    } else if flags.non_breaking_feature_added {
        BumpLevel::Minor
    } else if flags.docs_or_silkscreen_only {
        BumpLevel::Patch
    } else {
        BumpLevel::None
    }
}

impl HwSemVer {
    #[must_use]
    pub const fn new(major: u32, minor: u32, patch: u32) -> Self {
        Self { major, minor, patch }
    }

    #[must_use]
    pub const fn bump(self, level: BumpLevel) -> Self {
        match level {
            BumpLevel::None => self,
            BumpLevel::Patch => Self {
                major: self.major,
                minor: self.minor,
                patch: self.patch + 1,
            },
            BumpLevel::Minor => Self {
                major: self.major,
                minor: self.minor + 1,
                patch: 0,
            },
            BumpLevel::Major => Self {
                major: self.major + 1,
                minor: 0,
                patch: 0,
            },
        }
    }
}

impl fmt::Display for HwSemVer {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "v{}.{}.{}", self.major, self.minor, self.patch)
    }
}
