export type FieldDefinition = {
  name: string
  label: string
  type?: 'text' | 'textarea' | 'markdown' | 'number' | 'checkbox' | 'select' | 'tags' | 'media' | 'media-multiple' | 'json' | 'date'
  required?: boolean
  placeholder?: string
  options?: string[]
  help?: string
  wide?: boolean
}
export type ResourceDefinition = { title: string; singular: string; description: string; endpoint: string; columns: { key: string; label: string }[]; fields: FieldDefinition[]; searchable?: boolean }

export const resourceDefinitions: Record<string, ResourceDefinition> = {
  projects: {
    title: 'Projects', singular: 'project', description: 'Showcase the systems, applications and engineering work you have built.', endpoint: 'projects',
    columns: [{ key: 'title', label: 'Project' }, { key: 'category', label: 'Category' }, { key: 'status', label: 'Visibility' }, { key: 'is_featured', label: 'Featured' }],
    fields: [
      { name: 'title', label: 'Project title', required: true }, { name: 'title_ar', label: 'Title (Arabic)' }, { name: 'slug', label: 'URL slug', help: 'Leave empty to generate it from the title.' },
      { name: 'category', label: 'Category', type: 'select', options: ['Full-Stack', 'Backend', 'AI Application', 'Machine Learning', 'RAG', 'Automation', 'Open Source', 'Software Engineering', 'Other'] },
      { name: 'status', label: 'Publication status', type: 'select', options: ['draft', 'published', 'archived'] }, { name: 'project_status', label: 'Project status', type: 'select', options: ['Completed', 'In progress', 'Maintained', 'Archived'] },
      { name: 'is_featured', label: 'Feature on homepage', type: 'checkbox' }, { name: 'sort_order', label: 'Display order', type: 'number' },
      { name: 'excerpt', label: 'Short summary', type: 'textarea', wide: true }, { name: 'excerpt_ar', label: 'Short summary (Arabic)', type: 'textarea', wide: true },
      { name: 'description', label: 'Full description', type: 'markdown', wide: true }, { name: 'description_ar', label: 'Full description (Arabic)', type: 'markdown', wide: true },
      { name: 'problem', label: 'Problem (English)', type: 'markdown', wide: true }, { name: 'problem_ar', label: 'المشكلة (عربي)', type: 'markdown', wide: true },
      { name: 'solution', label: 'Solution (English)', type: 'markdown', wide: true }, { name: 'solution_ar', label: 'الحل (عربي)', type: 'markdown', wide: true },
      { name: 'contribution', label: 'My contribution (English)', type: 'markdown', wide: true, help: 'Describe only the work you personally completed. Separate it from team contributions.' },
      { name: 'contribution_ar', label: 'مساهمتي الفعلية (عربي)', type: 'markdown', wide: true },
      { name: 'architecture', label: 'Architecture (English)', type: 'markdown', wide: true }, { name: 'architecture_ar', label: 'المعمارية (عربي)', type: 'markdown', wide: true },
      { name: 'engineering_decisions', label: 'Engineering decisions (English)', type: 'markdown', wide: true }, { name: 'engineering_decisions_ar', label: 'القرارات الهندسية (عربي)', type: 'markdown', wide: true },
      { name: 'challenges', label: 'Challenges & resolutions (English)', type: 'markdown', wide: true }, { name: 'challenges_ar', label: 'التحديات وكيفية معالجتها (عربي)', type: 'markdown', wide: true },
      { name: 'results', label: 'Verifiable results (English)', type: 'markdown', wide: true, help: 'Use measurable or verifiable outcomes only. Leave blank when no reliable result is available.' },
      { name: 'results_ar', label: 'النتائج القابلة للتحقق (عربي)', type: 'markdown', wide: true },
      { name: 'features', label: 'Key features', type: 'tags', help: 'Separate entries with commas.' }, { name: 'technologies', label: 'Technologies', type: 'tags' }, { name: 'tags', label: 'Tags', type: 'tags' },
      { name: 'video_media_id', label: 'Uploaded video (MP4/WebM)', type: 'media', help: 'Upload MP4/WebM (up to 100 MB) in Media Library, then choose it here. An uploaded video takes priority over the external link below.' }, { name: 'video_url', label: 'Video URL (YouTube/Vimeo)', help: 'Optional fallback: paste a YouTube or Vimeo link. Shown only when no uploaded video is selected.' }, { name: 'github_url', label: 'GitHub repository URL' }, { name: 'live_url', label: 'Live demo URL' }, { name: 'documentation_url', label: 'Documentation URL' }, { name: 'start_date', type: 'date', label: 'Start date' }, { name: 'completion_date', type: 'date', label: 'Completion date' },
      { name: 'cover_media_id', label: 'Cover image', type: 'media' }, { name: 'media_ids', label: 'Project gallery images', type: 'media-multiple', wide: true, help: 'Choose uploaded images from your media library. You can reuse the same asset across projects.' },
      { name: 'seo_title', label: 'SEO title' }, { name: 'seo_description', label: 'SEO description', type: 'textarea', wide: true },
    ],
  },
  research: {
    title: 'AI & ML Research', singular: 'research item', description: 'Publish research notes, experiments, papers and technical investigations.', endpoint: 'research',
    columns: [{ key: 'title', label: 'Research' }, { key: 'category', label: 'Category' }, { key: 'publication_date', label: 'Publication date' }, { key: 'status', label: 'Visibility' }],
    fields: [
      { name: 'title', label: 'Research title', required: true }, { name: 'title_ar', label: 'Title (Arabic)' }, { name: 'slug', label: 'URL slug', help: 'Leave empty to generate it from the title.' },
      { name: 'category', label: 'Research category', type: 'select', options: ['AI Research', 'Machine Learning', 'Deep Learning', 'NLP', 'Computer Vision', 'RAG Systems', 'Technical Investigation', 'Other'] },
      { name: 'status', label: 'Publication status', type: 'select', options: ['draft', 'published', 'archived'] }, { name: 'is_featured', label: 'Feature on homepage', type: 'checkbox' },
      { name: 'abstract', label: 'Abstract', type: 'textarea', wide: true }, { name: 'abstract_ar', label: 'Abstract (Arabic)', type: 'textarea', wide: true },
      { name: 'description', label: 'Full description', type: 'markdown', wide: true }, { name: 'description_ar', label: 'Full description (Arabic)', type: 'markdown', wide: true },
      { name: 'methodology', label: 'Research methodology', type: 'markdown', wide: true }, { name: 'methodology_ar', label: 'منهجية البحث (عربي)', type: 'markdown', wide: true }, { name: 'findings', label: 'Key findings', type: 'markdown', wide: true }, { name: 'findings_ar', label: 'النتائج الرئيسية (عربي)', type: 'markdown', wide: true },
      { name: 'technologies', label: 'Technologies', type: 'tags' }, { name: 'publication_date', type: 'date', label: 'Publication date' }, { name: 'paper_url', label: 'Paper URL' }, { name: 'doi', label: 'DOI' },
      { name: 'pdf_media_id', label: 'PDF attachment', type: 'media' }, { name: 'cover_media_id', label: 'Cover image', type: 'media' },
      { name: 'references', label: 'References (JSON)', type: 'json', wide: true, help: 'Example: [{"label":"Paper","url":"https://..."}]' }, { name: 'related_project_ids', label: 'Related project IDs', type: 'tags' },
      { name: 'seo_title', label: 'SEO title' }, { name: 'seo_description', label: 'SEO description', type: 'textarea', wide: true },
    ],
  },
  articles: {
    title: 'Blog & Articles', singular: 'article', description: 'Write and publish technical articles, tutorials and engineering notes.', endpoint: 'articles',
    columns: [{ key: 'title', label: 'Article' }, { key: 'category', label: 'Category' }, { key: 'published_at', label: 'Published' }, { key: 'status', label: 'Status' }],
    fields: [
      { name: 'title', label: 'Article title', required: true }, { name: 'title_ar', label: 'Title (Arabic)' }, { name: 'slug', label: 'URL slug', help: 'Leave empty to generate it from the title.' },
      { name: 'excerpt', label: 'Short excerpt', type: 'textarea', wide: true }, { name: 'excerpt_ar', label: 'Short excerpt (Arabic)', type: 'textarea', wide: true },
      { name: 'category', label: 'Category', type: 'select', options: ['Artificial Intelligence', 'Machine Learning', 'Deep Learning', 'Python', 'Backend Development', 'FastAPI', 'Software Architecture', 'Database Engineering', 'RAG Systems', 'Software Engineering', 'Tutorials', 'General'] },
      { name: 'status', label: 'Publication status', type: 'select', options: ['draft', 'published', 'archived'] }, { name: 'is_featured', label: 'Featured article', type: 'checkbox' },
      { name: 'author', label: 'Author' }, { name: 'reading_time', label: 'Reading time (minutes)', type: 'number' }, { name: 'published_at', label: 'Publication date / time', placeholder: 'YYYY-MM-DDTHH:MM', help: 'Format: YYYY-MM-DDTHH:MM (leave empty to publish immediately)' },
      { name: 'content', label: 'Article content (Markdown)', type: 'markdown', wide: true, help: 'Supports Markdown, tables, links and fenced code blocks with syntax highlighting.' },
      { name: 'content_ar', label: 'Article content (Arabic)', type: 'markdown', wide: true }, { name: 'tags', label: 'Tags', type: 'tags' },
      { name: 'pdf_media_id', label: 'PDF attachment', type: 'media', help: 'Choose a PDF from the Media Library; visitors get a download button.' }, { name: 'cover_media_id', label: 'Cover image', type: 'media' }, { name: 'social_image_media_id', label: 'Social sharing image', type: 'media' },
      { name: 'seo_title', label: 'SEO title' }, { name: 'seo_description', label: 'SEO description', type: 'textarea', wide: true },
    ],
  },
  skills: {
    title: 'Skills & Technologies', singular: 'skill', description: 'Organize your technical toolkit and choose how it appears on the website.', endpoint: 'skills',
    columns: [{ key: 'name', label: 'Skill' }, { key: 'category', label: 'Category' }, { key: 'sort_order', label: 'Display order' }, { key: 'is_visible', label: 'Visible' }],
    fields: [{ name: 'name', label: 'Skill name', required: true }, { name: 'name_ar', label: 'Name (Arabic)' }, { name: 'category', label: 'Category', type: 'select', options: ['Programming Languages', 'Frontend', 'Backend', 'Databases', 'AI & Machine Learning', 'Frameworks', 'DevOps & Tools', 'Software Engineering', 'Other'] }, { name: 'icon', label: 'Icon name (optional)' }, { name: 'description', label: 'Description', type: 'textarea', wide: true }, { name: 'description_ar', label: 'الوصف (عربي)', type: 'textarea', wide: true }, { name: 'sort_order', label: 'Display order', type: 'number' }, { name: 'is_visible', label: 'Visible on website', type: 'checkbox' }],
  },
  experiences: {
    title: 'Experience', singular: 'experience entry', description: 'Manage professional roles, freelance work, internships and engineering experience.', endpoint: 'experiences',
    columns: [{ key: 'role', label: 'Role' }, { key: 'organization', label: 'Organization' }, { key: 'start_date', label: 'Start' }, { key: 'is_current', label: 'Current' }],
    fields: [{ name: 'role', label: 'Role / position', required: true }, { name: 'role_ar', label: 'Role (Arabic)' }, { name: 'organization', label: 'Organization' }, { name: 'organization_ar', label: 'Organization (Arabic)' }, { name: 'location', label: 'Location' }, { name: 'location_ar', label: 'Location (Arabic)' }, { name: 'start_date', type: 'date', label: 'Start date' }, { name: 'end_date', type: 'date', label: 'End date' }, { name: 'is_current', label: 'Currently in this role', type: 'checkbox' }, { name: 'description', label: 'Description', type: 'markdown', wide: true }, { name: 'description_ar', label: 'Description (Arabic)', type: 'markdown', wide: true }, { name: 'sort_order', label: 'Display order', type: 'number' }, { name: 'is_visible', label: 'Visible on website', type: 'checkbox' }],
  },
  education: {
    title: 'Education', singular: 'education entry', description: 'Manage academic background, degrees and relevant study.', endpoint: 'education',
    columns: [{ key: 'institution', label: 'Institution' }, { key: 'degree', label: 'Degree' }, { key: 'field_of_study', label: 'Field of study' }, { key: 'end_date', label: 'End date' }],
    fields: [{ name: 'institution', label: 'Institution', required: true }, { name: 'institution_ar', label: 'Institution (Arabic)' }, { name: 'degree', label: 'Degree' }, { name: 'degree_ar', label: 'Degree (Arabic)' }, { name: 'field_of_study', label: 'Field of study' }, { name: 'field_of_study_ar', label: 'Field of study (Arabic)' }, { name: 'start_date', type: 'date', label: 'Start date' }, { name: 'end_date', type: 'date', label: 'End date' }, { name: 'description', label: 'Description', type: 'textarea', wide: true }, { name: 'description_ar', label: 'Description (Arabic)', type: 'textarea', wide: true }, { name: 'sort_order', label: 'Display order', type: 'number' }, { name: 'is_visible', label: 'Visible on website', type: 'checkbox' }],
  },
  certifications: {
    title: 'Certifications', singular: 'certification', description: 'Add certifications, courses and verified professional achievements.', endpoint: 'certifications',
    columns: [{ key: 'name', label: 'Certification' }, { key: 'issuer', label: 'Issuer' }, { key: 'issue_date', label: 'Issue date' }, { key: 'is_visible', label: 'Visible' }],
    fields: [{ name: 'name', label: 'Certification name', required: true }, { name: 'name_ar', label: 'Certification name (Arabic)' }, { name: 'issuer', label: 'Issuing organization' }, { name: 'issuer_ar', label: 'Issuing organization (Arabic)' }, { name: 'issue_date', type: 'date', label: 'Issue date' }, { name: 'credential_url', label: 'Credential URL' }, { name: 'description', label: 'Description', type: 'textarea', wide: true }, { name: 'description_ar', label: 'Description (Arabic)', type: 'textarea', wide: true }, { name: 'sort_order', label: 'Display order', type: 'number' }, { name: 'is_visible', label: 'Visible on website', type: 'checkbox' }],
  },
}
