# IAM Identity Center User Access Consolidator

A web application to retrieve and export AWS IAM Identity Center user information including groups, account access, and permission sets.

## Features

- Retrieve all users from IAM Identity Center
- Display user groups and memberships
- Show account-level access and permission sets
- List managed policies attached to permission sets
- Export data to CSV format
- Support for SSO credentials and temporary credentials

## Setup

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Run the application:
```bash
python app.py
```

3. Open your browser to: http://localhost:5000

## Usage

### Authentication Options

**Option 1: Use Default AWS Credentials**
- Leave Access Key, Secret Key, and Session Token fields empty
- The app will use credentials from ~/.aws/credentials or environment variables

**Option 2: Provide Credentials Manually**
- Enter Access Key ID and Secret Access Key
- Optionally add Session Token for temporary/SSO credentials

### Getting SSO Credentials

To use SSO credentials:
```bash
aws sso login --profile <your-profile>
aws configure export-credentials --profile <your-profile>
```

Copy the AccessKeyId, SecretAccessKey, and SessionToken from the output.

### Steps

1. Enter your AWS region (e.g., us-east-1)
2. Provide credentials or leave empty for default
3. Click "Fetch User Data"
4. View results in the table
5. Click "Export to CSV" to download the data

## Required IAM Permissions

The credentials used must have the following permissions:
- sso:ListInstances
- sso-admin:ListPermissionSets
- sso-admin:DescribePermissionSet
- sso-admin:ListAccountsForProvisionedPermissionSet
- sso-admin:ListAccountAssignments
- sso-admin:ListManagedPoliciesInPermissionSet
- identitystore:ListUsers
- identitystore:ListGroups
- identitystore:DescribeGroup
- identitystore:ListGroupMembershipsForMember

## Output

The application displays:
- Username
- Groups the user belongs to
- Account IDs the user has access to
- Permission sets assigned
- Managed policies in each permission set

CSV export includes all this information in a flat format for easy analysis.
