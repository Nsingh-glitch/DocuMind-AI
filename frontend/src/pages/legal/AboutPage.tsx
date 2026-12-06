import { SITE_CONFIG } from "../../data/siteConfig";
import { PublicPageHeading } from "../../components/PublicPageLayout";

const capabilities = [
  {
    title: "Hybrid RAG Chat",
    description: "Ask questions across a knowledge base and review answers with source citations.",
  },
  {
    title: "Structured Extraction",
    description: "Turn documents into structured fields and export extracted data as CSV.",
  },
  {
    title: "Version Comparison",
    description: "Track document versions and understand what changed between them.",
  },
  {
    title: "Knowledge Base Insights",
    description: "Surface themes and useful takeaways across the documents in a workspace.",
  },
  {
    title: "Notion and Google Drive Sync",
    description: "Bring selected workspace pages and Drive files into your knowledge base.",
  },
];

export function AboutPage() {
  return (
    <article className="public-page">
      <PublicPageHeading
        eyebrow="COMPANY"
        title="Make your documents work for you."
        description={`${SITE_CONFIG.appName} helps teams turn scattered documents into knowledge they can search, understand, and use. Our mission is to make reliable answers and document workflows more accessible to every team.`}
      />
      <div className="public-card-grid">
        {capabilities.map((capability) => (
          <section className="panel public-feature-card" key={capability.title}>
            <h2>{capability.title}</h2>
            <p>{capability.description}</p>
          </section>
        ))}
      </div>
      <section className="panel public-prose">
        <h2>Designed with security in mind</h2>
        <p>
          We build around careful access controls, protected data handling, and
          clear user control over connected sources. You choose the documents
          and integrations used in your workspace, and can manage or remove
          them as needed.
        </p>
      </section>
    </article>
  );
}
