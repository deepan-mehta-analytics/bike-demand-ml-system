### Found today

${log.extracted_label.summary}

### What the tags mean

- **Act now:** may cost money or break the app today.
- **Check soon:** look within a day or two.
- **Can wait:** usually fixes itself; act only if it keeps repeating.

### Where to look

- [Billing report](https://console.cloud.google.com/billing)
- [Audit run logs](https://console.cloud.google.com/run/detail/us-central1/cost-audit/logs?project=bike-demand-ml-system)
- [Live station feed logs](https://console.cloud.google.com/run/detail/us-central1/gbfs-poller/logs?project=bike-demand-ml-system)
- Slack **#cost-alerts** has the same list.

### About this email

A check runs every day at 09:00 UTC (14:30 IST) and emails only when it finds something that could cost money or break the dashboard. Even without this email, the ₹2000 monthly budget emails you at 25 / 50 / 90 / 100% and cuts billing automatically at 100%.
