import codeOfConduct from "../../markdowns/code-of-conduct.md";
import competitionsRules from "../../markdowns/policies/competitions-rules.md";
import memberSafeguarding from "../../markdowns/policies/member-safeguarding.md";
import travelSafeguarding from "../../markdowns/policies/travel-safeguarding.md";
import youngAdultSafeguarding from "../../markdowns/policies/young-adult-safeguarding.md";

const SAFEGUARDING = "safeguarding@indiaultimate.org";

export const GROUPS = [
  {
    name: "Safeguarding",
    policies: [
      {
        slug: "member-safeguarding",
        title: "Member safeguarding policy",
        summary:
          "How India Ultimate prevents harassment and abuse, and how a complaint is handled",
        text: memberSafeguarding,
        email: SAFEGUARDING
      },
      {
        slug: "young-adult-safeguarding",
        title: "Young adult safeguarding policy",
        summary: "Extra care for players aged 18–24: boundaries and power",
        text: youngAdultSafeguarding,
        email: SAFEGUARDING
      },
      {
        slug: "travel-safeguarding",
        title: "Travel safeguarding policy",
        summary:
          "Keeping everyone safe on trips: supervision, rooms, alcohol and reporting",
        text: travelSafeguarding,
        email: SAFEGUARDING
      },
      {
        slug: "code-of-conduct",
        title: "Safeguarding code of conduct",
        summary: "What every member agrees to each season",
        text: codeOfConduct,
        email: SAFEGUARDING
      }
    ]
  },
  {
    name: "Competitions",
    policies: [
      {
        slug: "competitions-rules",
        title: "Competitions rules 2026–27",
        summary:
          "Tournament rules, fee deadlines, spirit scores and penalties this season",
        text: competitionsRules,
        email: "competitions@indiaultimate.org"
      }
    ]
  }
];

export const findPolicy = slug =>
  GROUPS.flatMap(group => group.policies).find(p => p.slug === slug);
