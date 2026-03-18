from flask import Flask, render_template, request, jsonify, send_file, redirect, url_for
import boto3
from botocore.exceptions import ClientError
import json
import csv
from io import StringIO, BytesIO
from datetime import datetime

app = Flask(__name__)

# Store data in memory
user_data_store = {}

def get_identity_store_id(sso_admin_client):
    response = sso_admin_client.list_instances()
    return response['Instances'][0]['IdentityStoreId']

def get_all_users(identitystore_client, identity_store_id):
    users = []
    paginator = identitystore_client.get_paginator('list_users')
    for page in paginator.paginate(IdentityStoreId=identity_store_id):
        users.extend(page['Users'])
    return users

def get_user_groups(identitystore_client, identity_store_id, user_id):
    groups = []
    group_details = []
    paginator = identitystore_client.get_paginator('list_group_memberships_for_member')
    for page in paginator.paginate(IdentityStoreId=identity_store_id, MemberId={'UserId': user_id}):
        for membership in page['GroupMemberships']:
            group_id = membership['GroupId']
            group = identitystore_client.describe_group(IdentityStoreId=identity_store_id, GroupId=group_id)
            groups.append(group['DisplayName'])
            group_details.append({'id': group_id, 'name': group['DisplayName']})
    return groups, group_details

def get_account_name(organizations_client, account_id):
    try:
        response = organizations_client.describe_account(AccountId=account_id)
        return response['Account']['Name']
    except:
        return account_id

def get_account_assignments(sso_admin_client, instance_arn, identity_store_id, organizations_client):
    accounts = {}
    paginator = sso_admin_client.get_paginator('list_accounts_for_provisioned_permission_set')
    
    permission_sets = []
    ps_paginator = sso_admin_client.get_paginator('list_permission_sets')
    for page in ps_paginator.paginate(InstanceArn=instance_arn):
        permission_sets.extend(page['PermissionSets'])
    
    assignments = []
    account_names = {}
    
    for ps_arn in permission_sets:
        ps_details = sso_admin_client.describe_permission_set(InstanceArn=instance_arn, PermissionSetArn=ps_arn)
        ps_name = ps_details['PermissionSet']['Name']
        
        for page in paginator.paginate(InstanceArn=instance_arn, PermissionSetArn=ps_arn):
            for account_id in page.get('AccountIds', []):
                if account_id not in account_names:
                    account_names[account_id] = get_account_name(organizations_client, account_id)
                
                assign_paginator = sso_admin_client.get_paginator('list_account_assignments')
                for assign_page in assign_paginator.paginate(
                    InstanceArn=instance_arn,
                    AccountId=account_id,
                    PermissionSetArn=ps_arn
                ):
                    for assignment in assign_page['AccountAssignments']:
                        assignments.append({
                            'account_id': account_id,
                            'account_name': account_names[account_id],
                            'permission_set': ps_name,
                            'permission_set_arn': ps_arn,
                            'principal_type': assignment['PrincipalType'],
                            'principal_id': assignment['PrincipalId']
                        })
    
    return assignments

def get_permission_set_policies(sso_admin_client, instance_arn, ps_arn):
    policies = []
    inline_policy = None
    try:
        managed_policies = sso_admin_client.list_managed_policies_in_permission_set(
            InstanceArn=instance_arn, PermissionSetArn=ps_arn
        )
        for policy in managed_policies.get('AttachedManagedPolicies', []):
            policies.append(policy['Name'])
    except:
        pass
    
    try:
        inline_response = sso_admin_client.get_inline_policy_for_permission_set(
            InstanceArn=instance_arn, PermissionSetArn=ps_arn
        )
        if inline_response.get('InlinePolicy'):
            inline_policy = 'InlinePolicy'
    except:
        pass
    
    return policies, inline_policy

@app.route('/')
def index():
    return render_template('login.html')

@app.route('/results')
def results():
    if 'data' not in user_data_store:
        return redirect(url_for('index'))
    return render_template('results.html')

@app.route('/fetch-data', methods=['POST'])
def fetch_data():
    try:
        data = request.json
        region = data['region']
        access_key = data.get('accessKey')
        secret_key = data.get('secretKey')
        session_token = data.get('sessionToken')
        
        session_params = {'region_name': region}
        if access_key and secret_key:
            session_params['aws_access_key_id'] = access_key
            session_params['aws_secret_access_key'] = secret_key
            if session_token:
                session_params['aws_session_token'] = session_token
        
        session = boto3.Session(**session_params)
        sso_admin_client = session.client('sso-admin')
        identitystore_client = session.client('identitystore')
        organizations_client = session.client('organizations')
        
        instances = sso_admin_client.list_instances()
        instance_arn = instances['Instances'][0]['InstanceArn']
        identity_store_id = instances['Instances'][0]['IdentityStoreId']
        
        users = get_all_users(identitystore_client, identity_store_id)
        assignments = get_account_assignments(sso_admin_client, instance_arn, identity_store_id, organizations_client)
        
        permission_set_policies = {}
        for assignment in assignments:
            ps_arn = assignment['permission_set_arn']
            if ps_arn not in permission_set_policies:
                policies, inline = get_permission_set_policies(sso_admin_client, instance_arn, ps_arn)
                permission_set_policies[ps_arn] = {'managed': policies, 'inline': inline}
        
        result = []
        for user in users:
            user_id = user['UserId']
            username = user['UserName']
            groups, group_details = get_user_groups(identitystore_client, identity_store_id, user_id)
            
            user_assignments = [a for a in assignments if a['principal_id'] == user_id and a['principal_type'] == 'USER']
            
            group_access = {}
            for group_detail in group_details:
                group_id = group_detail['id']
                group_name = group_detail['name']
                group_assigns = [a for a in assignments if a['principal_id'] == group_id and a['principal_type'] == 'GROUP']
                
                group_accounts = {}
                for assignment in group_assigns:
                    account_id = assignment['account_id']
                    account_name = assignment['account_name']
                    ps_name = assignment['permission_set']
                    ps_arn = assignment['permission_set_arn']
                    policy_data = permission_set_policies.get(ps_arn, {'managed': [], 'inline': None})
                    
                    if account_id not in group_accounts:
                        group_accounts[account_id] = {
                            'account_name': account_name,
                            'permissions': []
                        }
                    group_accounts[account_id]['permissions'].append({
                        'permission_set': ps_name,
                        'policies': policy_data['managed'],
                        'inline': policy_data['inline']
                    })
                
                if group_accounts:
                    group_access[group_name] = group_accounts
            
            direct_access = {}
            for assignment in user_assignments:
                account_id = assignment['account_id']
                account_name = assignment['account_name']
                ps_name = assignment['permission_set']
                ps_arn = assignment['permission_set_arn']
                policy_data = permission_set_policies.get(ps_arn, {'managed': [], 'inline': None})
                
                if account_id not in direct_access:
                    direct_access[account_id] = {
                        'account_name': account_name,
                        'permissions': []
                    }
                direct_access[account_id]['permissions'].append({
                    'permission_set': ps_name,
                    'policies': policy_data['managed'],
                    'inline': policy_data['inline']
                })
            
            result.append({
                'username': username,
                'user_id': user_id,
                'groups': groups,
                'group_access': group_access,
                'direct_access': direct_access
            })
        
        user_data_store['data'] = result
        return jsonify({'success': True, 'data': result})
    
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 400

@app.route('/get-data', methods=['GET'])
def get_data():
    if 'data' in user_data_store:
        return jsonify({'success': True, 'data': user_data_store['data']})
    return jsonify({'success': False, 'error': 'No data found'}), 404

@app.route('/clear-session', methods=['POST'])
def clear_session():
    user_data_store.clear()
    return jsonify({'success': True})

@app.route('/export-csv', methods=['POST'])
def export_csv():
    data = request.json['data']
    
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(['Username', 'User ID', 'Access Type', 'Group Name', 'Account ID', 'Account Name', 'Permission Set', 'Managed Policies', 'Inline Policy'])
    
    for user in data:
        username = user['username']
        user_id = user['user_id']
        
        if user['direct_access']:
            for account_id, details in user['direct_access'].items():
                for perm in details['permissions']:
                    writer.writerow([
                        username, user_id, 'Direct', '', 
                        account_id, details['account_name'],
                        perm['permission_set'], 
                        ', '.join(perm['policies']),
                        'Yes' if perm.get('inline') else 'No'
                    ])
        
        if user['group_access']:
            for group_name, accounts in user['group_access'].items():
                for account_id, details in accounts.items():
                    for perm in details['permissions']:
                        writer.writerow([
                            username, user_id, 'Group', group_name,
                            account_id, details['account_name'],
                            perm['permission_set'], 
                            ', '.join(perm['policies']),
                            'Yes' if perm.get('inline') else 'No'
                        ])
        
        if not user['direct_access'] and not user['group_access']:
            writer.writerow([username, user_id, 'None', '', '', '', '', '', ''])
    
    output.seek(0)
    return send_file(
        BytesIO(output.getvalue().encode('utf-8')),
        mimetype='text/csv',
        as_attachment=True,
        download_name=f'iam_identity_center_users_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv'
    )

if __name__ == '__main__':
    app.run(debug=True, port=5000)
