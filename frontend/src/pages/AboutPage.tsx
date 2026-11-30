import { BookOpenCheck, Code2, Database, ShieldCheck } from "lucide-react";
import { PageHeader } from "../components/PageHeader";

const capabilities = [
  { icon: BookOpenCheck, title: "Exercise catalog", description: "Browse project-defined Python exercises and their official test suites." },
  { icon: Code2, title: "Isolated evaluations", description: "Run submitted solutions in disposable Docker containers with configured resource limits." },
  { icon: Database, title: "Saved reports", description: "Review evaluation results, history, and database-backed activity summaries." },
];

export function AboutPage() {
  return (
    <>
      <PageHeader
        eyebrow="About this workspace"
        title="Python Code Evaluator"
        description="A local learning project for practicing Python and exploring backend, frontend, and testing workflows."
      />
      <section className="about-overview surface-card" aria-label="Project information">
        <div className="about-version"><span>Version</span><strong>3.0.0</strong></div>
        <h2>Built for local, single-user practice</h2>
        <p>
          The platform connects a Python exercise catalog to an editor, isolated evaluation runner,
          saved reports, and a dashboard based on recorded evaluation data.
        </p>
        <div className="about-capabilities">
          {capabilities.map(({ icon: Icon, title, description }) => (
            <article key={title}>
              <Icon size={18} aria-hidden="true" />
              <div><h3>{title}</h3><p>{description}</p></div>
            </article>
          ))}
        </div>
      </section>
      <section className="about-details surface-card" aria-label="Technology and security">
        <div>
          <h2>Technology</h2>
          <p>FastAPI, Pydantic, SQLAlchemy, SQLite, Alembic, React, TypeScript, Vite, Tailwind CSS, and Monaco Editor.</p>
          <a href="https://github.com/samansmd94/python-code-evaluator" target="_blank" rel="noreferrer">
            View the project on GitHub <span aria-hidden="true">↗</span>
          </a>
        </div>
        <div className="about-security">
          <ShieldCheck size={19} aria-hidden="true" />
          <div>
            <h2>Execution and security scope</h2>
            <p>
              Submitted code is intended to run in Docker containers with network access disabled
              and resource limits. Container isolation reduces risk but is not a perfect security
              boundary or a guarantee of production-grade protection. This application is for local,
              single-user use and is not designed for public or multi-user deployment.
            </p>
          </div>
        </div>
      </section>
    </>
  );
}
