import type { Metadata } from "next";
import { SubmitForm } from "@/components/intel/PromptTools";

export const metadata: Metadata = { title: "List a hackathon — InterAgent Protocol", robots: { index: false } };

export default function SubmitEvent() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Hackathons</span>
        <h1>List an event</h1>
        <p className="s-lead">
          Copy details from the official event page. A moderator checks them against that page before publishing. Leave
          anything you are unsure about empty; it will show as &quot;not stated&quot;.
        </p>
      </section>
      <SubmitForm
        endpoint="/intel/submit/hackathons"
        initial={{ format: "online" }}
        lists={["themes", "technologies"]}
        done="Thanks. A moderator will check the event against its official page before publishing it."
        fields={[
          { key: "name", label: "Event name", required: true },
          { key: "organizer", label: "Organiser", required: true },
          { key: "organizer_type", label: "Organiser type", type: "select", options: [["company", "Company"], ["university", "University"], ["government", "Government"], ["community", "Community"]] },
          { key: "url", label: "Official event page (https)", type: "url", required: true },
          { key: "registration_url", label: "Registration page", type: "url" },
          { key: "description", label: "Description", type: "textarea" },
          { key: "format", label: "Format", type: "select", options: [["online", "Online"], ["offline", "In person"], ["hybrid", "Hybrid"]], required: true },
          { key: "city", label: "City" },
          { key: "country", label: "Country" },
          { key: "registration_deadline", label: "Registration closes", type: "datetime-local" },
          { key: "starts_at", label: "Starts", type: "datetime-local" },
          { key: "submission_deadline", label: "Submissions due", type: "datetime-local" },
          { key: "ends_at", label: "Ends", type: "datetime-local" },
          { key: "themes", label: "Themes", hint: "Comma-separated, e.g. agents, llm, computer vision" },
          { key: "technologies", label: "Required technologies", hint: "Comma-separated" },
          { key: "prize", label: "Prize, as the organiser states it" },
          { key: "prize_usd", label: "Prize pool in USD (number)", type: "number" },
          { key: "team_size", label: "Team size", hint: "e.g. 1-4" },
          { key: "eligibility", label: "Eligibility", type: "textarea" },
          { key: "individuals", label: "Solo entries allowed", type: "checkbox" },
          { key: "students", label: "Open to students", type: "checkbox" },
          { key: "beginner_friendly", label: "Beginner-friendly", type: "checkbox" },
          { key: "free", label: "Free to enter", type: "checkbox" },
          { key: "note", label: "Note for the moderator", type: "textarea" },
        ]}
      />
    </div>
  );
}
