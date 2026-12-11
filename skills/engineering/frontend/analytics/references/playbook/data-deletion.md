# Data Deletion

[← Back to Playbook](README.md)

## When should data be deleted?

### Data that is expected to live in Amplitude

- Anonymized or pseudonymized usage data
- Event data (user interactions such as clicks, page views, feature usage, workflow completions)
- Contextual metadata (device type, browser, location, workspace/organization identifiers, feature flags, experiment assignments, etc.)

### Data that is NOT expected to be in Amplitude and should be deleted

Including but not limited to:

- Page titles
- Task titles
- Customer names
- etc.

### Incident response process

In case it was discovered that unexpected data was collected by Amplitude, the following process should be followed:

1. Submit a security concern according to the instructions on this page (Incident Response Management - Infosec).
2. A security engineer will evaluate the situation and, if necessary, they will start an Incident Response.
3. The security engineer will provide more guidance on when to execute the data deletion playbook.

## What is the process for deleting data?

The process to permanently delete data in Amplitude is described in this support document (Self-service data deletion in Amplitude).

### Before you begin

- Self-service data deletion requires Administrator privileges.
- Once you submit your deletion request to Amplitude, you can't cancel it or remove it from the queue.
- Please inform Data Engineering of the need to purge data as they may need to also purge data from the Data Warehouse.

### Submit a data deletion task

To delete Amplitude data, you must create a task. Self-service data deletion supports both events and properties.

When you delete events, Amplitude deletes all properties and property data associated with those events. When you delete properties, specify whether you want to limit deletion to properties attached to specific events, or to delete these properties for all events.

Add up to five clauses to each deletion task.

To create and submit a data deletion task, follow these steps:

1. Click the gear icon and navigate to **Organization settings > Self Service Data Deletion**.
2. Click **New Deletion Task**.
3. Name the task and specify the project holding the data you want to delete.
4. Under **Time Range**, set the beginning and ending dates for the data you want to delete. Times are based on server upload time, in UTC.
5. Under **Delete**, click **Add events or properties**.
6. From the dropdown, select the type of data you want to delete: an event, an event property, or a user property.
7. For events, select the specific events to delete. Amplitude will delete those events and all properties associated with them. For properties, select the properties you'd like to delete, and specify whether you want to delete them for all events or specific events only. If you want to delete for specific events only, select them in the next dropdown that appears.
8. Click **Next** to move to the verification screen. If your task is set up the way you want it, click **Next** to confirm.
9. Follow the instructions in the modal that appears and click **Delete**. You can't undo this action.

See the statuses of all existing tasks on the Home page. The speed at which Amplitude processes your deletion request depends on the current volume of requests.
