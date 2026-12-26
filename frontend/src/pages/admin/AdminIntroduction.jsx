
import "./AdminIntroduction.css";

export default function AdminIntroduction() {
  return (
    <div className="page-container admin-intro">
      <div className="page-header">
        <div>
          <h1>Admin Introduction</h1>
          <p>Guide to preparing datasets and creating challenges.</p>
        </div>
      </div>

      <section className="intro-section">
        <h2>1. Dataset Format</h2>
        <p>All datasets must be uploaded as ZIP files containing CSV files.</p>

        <h3>Training Data</h3>
        <p>Contains input features and ground-truth labels for model training.</p>

        <h3>Evaluation Data</h3>
        <p>upload two ZIP files:</p>

        <div className="intro-info-grid">
          <div className="intro-info-card">
            <h4>Unlabeled Data</h4>
            <p>Input features used by participants to generate predictions.</p>
          </div>
          <div className="intro-info-card">
            <h4>Labeled Data</h4>
            <p>Ground-truth labels used to evaluate submissions.</p>
          </div>
        </div>
      </section>

      <section className="intro-section">
        <h2>2. Required Predictions</h2>
        <p>Defines the fields participants must include in their predictions.</p>

        <div className="intro-table-wrapper">
          <table>
            <thead>
              <tr>
                <th>Type</th>
                <th>Description</th>
                <th>Example</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Boolean</td>
                <td>True or false</td>
                <td>is_fraud</td>
              </tr>
              <tr>
                <td>Range</td>
                <td>Numerical value</td>
                <td>risk_score</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p>At least one field is required. Field names must be unique.</p>
      </section>

      <section className="intro-section">
        <h2>3. Creating a New Challenge</h2>
        <div className="intro-steps">
          {[
            ["01", "Basic Information", "Enter the challenge name, description, start date and end date."],
            ["02", "Evaluation Settings", "Set the evaluation time and dates (YYYY-MM-DD, comma-separated)."],
            ["03", "Required Predictions", "Add the prediction fields and select Boolean or Range."],
            ["04", "Training Data", "Upload the training dataset as a ZIP file."],
            ["05", "Evaluation Data", "Upload the unlabeled and labeled ZIP files for each evaluation day."],
            ["06", "Publish", "Review the configuration and click Publish Challenge."]
          ].map(([number, title, description]) => (
            <div className="intro-step" key={number}>
              <span className="intro-step-number">{number}</span>
              <div>
                <h3>{title}</h3>
                <p>{description}</p>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
