---
---

# Accepted Papers

{% if site.data.accepted_papers and site.data.accepted_papers.size > 0 %}
{% assign accepted_papers = site.data.accepted_papers | sort: 'number' %}
{% if site.data.poster_sessions and site.data.poster_sessions.size > 0 %}
All accepted papers are presented as posters in Hall C1 (the NeurIPS poster hall) on Saturday, December 12, 2026; talks and panels are in Atlanta Hall C3. Papers are listed by OpenReview submission number within each session; see the [schedule](/schedule) for the full program.

{% assign session_times = "10:00am - 11:00am|2:15pm - 3:15pm" | split: "|" %}
{% for session_number in (1..2) %}
<h2 id="poster-session-{{ session_number }}">Poster Session {{ session_number }} ({{ session_times[forloop.index0] }})</h2>
<ul class="paper-list">
  {% for paper in accepted_papers %}
  {% assign key = paper.number | append: "" %}
  {% if site.data.poster_sessions[key] == session_number %}
  <li><span class="paper-number">#{{ paper.number }}</span>{{ paper.title | escape }} <a href="{{ paper.url | escape }}">[paper]</a></li>
  {% endif %}
  {% endfor %}
</ul>
{% endfor %}
{% else %}
<ol>
  {% for paper in accepted_papers %}
  <li>{{ paper.title | escape }} <a href="{{ paper.url | escape }}">[paper]</a></li>
  {% endfor %}
</ol>
{% endif %}

The list of accepted papers can also be found on [OpenReview](https://openreview.net/group?id=NeurIPS.cc/2026/Workshop/MATH-AI).
{% else %}
Accepted papers will be posted here after decisions are made.
{% endif %}

# Reviewers

{% if site.data.reviewer_acknowledgements and site.data.reviewer_acknowledgements.size > 0 %}
We thank the following reviewers for helping make the workshop possible (names are listed in alphabetical order by full name):

<ul class="reviewer-list">
  {% for reviewer in site.data.reviewer_acknowledgements %}
  <li>{{ reviewer.name | escape }}</li>
  {% endfor %}
</ul>
{% else %}
Reviewer acknowledgements will be posted here shortly before the workshop.
{% endif %}
