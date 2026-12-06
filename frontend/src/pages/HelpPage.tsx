import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { Link } from "react-router-dom";
import {
  PUBLIC_PAGE_LINKS,
  PublicPageHeading,
} from "../components/PublicPageLayout";

type HelpTab = "guide" | "faq";

const guideSteps = [
  {
    title: "Create a knowledge base",
    description: "Create a workspace knowledge base and give it a clear name for the documents it will contain.",
  },
  {
    title: "Upload or sync documents",
    description: "Upload supported files or connect Notion and Google Drive to import the content you choose.",
  },
  {
    title: "Chat with citations",
    description: "Ask a question in AI Chat and follow the citations back to the source documents.",
  },
  {
    title: "Compare documents and versions",
    description: "Open a document to review its versions and compare changes across revisions.",
  },
  {
    title: "Run structured extraction",
    description: "Choose an extraction task, define the fields you need, and export the results as CSV.",
  },
  {
    title: "Review knowledge-base insights",
    description: "Open Insights to explore recurring topics and useful takeaways from your knowledge base.",
  },
];

const faqItems = [
  {
    question: "Which file formats can I upload?",
    answer: "Common formats include PDF, DOCX, TXT, Markdown, CSV, and supported image files. Availability can vary by document processing capabilities.",
  },
  {
    question: "How do Notion and Google Drive sync work?",
    answer: "Connect an account, select the pages or files you want to import, and sync them to a knowledge base. Disconnecting stops future syncs; imported copies remain until you remove them.",
  },
  {
    question: "Is my data private?",
    answer: "Your workspace content is used to provide the features you request. See the Privacy Policy for data handling, safeguards, connected providers, and deletion requests.",
  },
  {
    question: "How does document versioning work?",
    answer: "When a document is updated or synced again, its version history helps you track changes and compare revisions.",
  },
  {
    question: "Can I export structured extraction results?",
    answer: "Yes. Structured extraction results can be downloaded as a CSV for use in spreadsheets and other tools.",
  },
  {
    question: "Is there a free tier?",
    answer: "A free tier is available for getting started. Any paid plan, feature limits, and pricing are shown in the product before you subscribe.",
  },
  {
    question: "How do I cancel a paid plan?",
    answer: "You can cancel anytime through your account billing controls or by contacting support. Cancellation prevents future renewals.",
  },
  {
    question: "When are refunds available?",
    answer: "Eligible duplicate, failed, or erroneous initial charges can be submitted for review within the refund period. See the Refund and Cancellation Policy for details.",
  },
  {
    question: "Can I delete my account and documents?",
    answer: "Yes. Contact support to request account or data deletion. Some records may be retained when required for legal, security, or accounting purposes.",
  },
];

export function HelpPage({ initialTab = "guide" }: { initialTab?: HelpTab }) {
  const [activeTab, setActiveTab] = useState<HelpTab>(initialTab);
  const [openFaq, setOpenFaq] = useState<string | null>(null);

  return (
    <article className="public-page">
      <PublicPageHeading
        eyebrow="HELP CENTER"
        title="How can we help?"
        description="Learn the essentials or find a quick answer to a common question."
      />
      <div className="public-help-tabs" role="tablist" aria-label="Help topics">
        <button
          className="public-help-tab"
          id="guide-tab"
          type="button"
          role="tab"
          aria-selected={activeTab === "guide"}
          aria-controls="guide-panel"
          onClick={() => setActiveTab("guide")}
        >
          How to Use Guide
        </button>
        <button
          className="public-help-tab"
          id="faq-tab"
          type="button"
          role="tab"
          aria-selected={activeTab === "faq"}
          aria-controls="faq-panel"
          onClick={() => setActiveTab("faq")}
        >
          FAQ
        </button>
      </div>
      {activeTab === "guide" ? (
        <section id="guide-panel" role="tabpanel" aria-labelledby="guide-tab">
          <ol className="public-steps">
            {guideSteps.map((step, index) => (
              <li className="panel public-help-card" key={step.title}>
                <span className="public-step-badge" aria-hidden="true">{index + 1}</span>
                <div><h2>{step.title}</h2><p>{step.description}</p></div>
              </li>
            ))}
          </ol>
        </section>
      ) : (
        <section id="faq-panel" className="public-faq-list" role="tabpanel" aria-labelledby="faq-tab">
          {faqItems.map((item, index) => (
            <section className="panel public-faq-item" key={item.question}>
              <button
                className="public-faq-question"
                id={`faq-question-${index}`}
                type="button"
                aria-expanded={openFaq === item.question}
                aria-controls={`faq-answer-${index}`}
                onClick={() => setOpenFaq(openFaq === item.question ? null : item.question)}
              >
                {item.question}
                <ChevronDown
                  size={14}
                  aria-hidden="true"
                  style={{
                    color: "var(--accent)",
                    transform: openFaq === item.question ? "rotate(180deg)" : "rotate(0deg)",
                    transition: "transform .2s ease",
                    flex: "0 0 auto",
                  }}
                />
              </button>
              <div
                className={`public-faq-answer ${openFaq === item.question ? "is-open" : ""}`}
                id={`faq-answer-${index}`}
                role="region"
                aria-labelledby={`faq-question-${index}`}
                aria-hidden={openFaq !== item.question}
              >
                <div><p>{item.answer}</p></div>
              </div>
            </section>
          ))}
        </section>
      )}
      <nav className="public-link-row" aria-label="Company and policy links">
        {PUBLIC_PAGE_LINKS.filter((link) => link.to !== "/faq").map((link) => (
          <Link key={link.to} to={link.to}>{link.label}</Link>
        ))}
      </nav>
    </article>
  );
}
