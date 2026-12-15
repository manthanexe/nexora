import java.security.SecureRandom
import jenkins.model.Jenkins
import hudson.model.ChoiceParameterDefinition
import hudson.model.ParametersDefinitionProperty
import hudson.model.StringParameterDefinition
import hudson.model.User
import hudson.plugins.git.BranchSpec
import hudson.plugins.git.GitSCM
import hudson.plugins.git.UserRemoteConfig
import hudson.security.FullControlOnceLoggedInAuthorizationStrategy
import hudson.security.HudsonPrivateSecurityRealm
import hudson.slaves.EnvironmentVariablesNodeProperty
import hudson.util.Secret
import jenkins.security.ApiTokenProperty
import com.cloudbees.jenkins.plugins.sshcredentials.impl.BasicSSHUserPrivateKey
import com.cloudbees.plugins.credentials.CredentialsScope
import com.cloudbees.plugins.credentials.SystemCredentialsProvider
import com.cloudbees.plugins.credentials.domains.Domain
import org.jenkinsci.plugins.plaincredentials.impl.StringCredentialsImpl
import org.jenkinsci.plugins.workflow.cps.CpsScmFlowDefinition
import org.jenkinsci.plugins.workflow.job.WorkflowJob

def randomHex(int bytesLen) {
    byte[] bytes = new byte[bytesLen]
    new SecureRandom().nextBytes(bytes)
    return bytes.collect { String.format('%02x', it) }.join()
}

def instance = Jenkins.get()

// 1. Security realm & authorization
if (!(instance.getSecurityRealm() instanceof HudsonPrivateSecurityRealm)) {
    def realm = new HudsonPrivateSecurityRealm(false)
    instance.setSecurityRealm(realm)
}
def realm = (HudsonPrivateSecurityRealm) instance.getSecurityRealm()

def adminPassFile = new File('/var/jenkins_home/.bridgeops-admin-password')
if (realm.getUser('bridgeops-admin') == null) {
    def adminPass = randomHex(16)
    realm.createAccount('bridgeops-admin', adminPass)
    adminPassFile.text = adminPass + '\n'
    println('[BridgeOps] Created Jenkins admin user bridgeops-admin.')
}

def apiUserName = System.getenv('JENKINS_USER') ?: 'bridgeops-api-user'
def apiUser = realm.getUser(apiUserName)
if (apiUser == null) {
    apiUser = realm.createAccount(apiUserName, randomHex(20))
    println("[BridgeOps] Created Jenkins API user ${apiUserName}.")
}

def strategy = new FullControlOnceLoggedInAuthorizationStrategy()
strategy.setAllowAnonymousRead(false)
instance.setAuthorizationStrategy(strategy)

// 2. Generate API token for FastAPI if not already generated
def apiTokenFile = new File('/var/jenkins_home/.bridgeops-api-token')
def tokenProp = apiUser.getProperty(ApiTokenProperty.class)
if (tokenProp == null) {
    tokenProp = new ApiTokenProperty()
    apiUser.addProperty(tokenProp)
}
def existingTokens = tokenProp.getTokenStore().getTokenListSortedByName()
def hasBridgeOpsToken = existingTokens.any { it.name == 'bridgeops-fastapi' }
if (!hasBridgeOpsToken && !apiTokenFile.exists()) {
    def generated = tokenProp.getTokenStore().generateNewToken('bridgeops-fastapi')
    apiUser.save()
    apiTokenFile.text = generated.plainValue + '\n'
    println("[BridgeOps] Generated API token for ${apiUserName}.")
}

// 3. Register callback secret credential from JENKINS_CALLBACK_TOKEN env var
def callbackToken = System.getenv('JENKINS_CALLBACK_TOKEN') ?: ''
if (callbackToken && callbackToken != 'replace_with_long_random_secret') {
    def store = SystemCredentialsProvider.getInstance().getStore()
    def domain = Domain.global()
    def existing = store.getCredentials(domain).find { it.id == 'bridgeops-callback-token' }
    def newCred = new StringCredentialsImpl(
        CredentialsScope.GLOBAL,
        'bridgeops-callback-token',
        'BridgeOps FastAPI callback authentication token',
        Secret.fromString(callbackToken.trim())
    )
    if (existing != null) {
        store.updateCredentials(domain, existing, newCred)
    } else {
        store.addCredentials(domain, newCred)
    }
    println('[BridgeOps] Configured Jenkins credential bridgeops-callback-token.')
}

// 3b. Register SSH private key credentials from read-only mounted host ~/.ssh if present
def syncSshKey = { String credId, String username, String keyFilePath, String desc ->
    def keyFile = new File(keyFilePath)
    if (keyFile.exists() && keyFile.isFile()) {
        def store = SystemCredentialsProvider.getInstance().getStore()
        def domain = Domain.global()
        def existing = store.getCredentials(domain).find { it.id == credId }
        def newCred = new BasicSSHUserPrivateKey(
            CredentialsScope.GLOBAL,
            credId,
            username,
            new BasicSSHUserPrivateKey.DirectEntryPrivateKeySource(keyFile.text),
            '',
            desc
        )
        if (existing != null) {
            store.updateCredentials(domain, existing, newCred)
        } else {
            store.addCredentials(domain, newCred)
        }
        println("[BridgeOps] Configured SSH credential ${credId} for user ${username}.")
    }
}
syncSshKey(
    System.getenv('AWS_EC2_SSH_CREDENTIAL_ID') ?: 'aws-ec2-ssh-key',
    System.getenv('AWS_EC2_SSH_USER') ?: 'ubuntu',
    '/bridgeops-ssh/bridgeops_ec2.pem',
    'BridgeOps AWS EC2 SSH key'
)
syncSshKey(
    System.getenv('PRIVATE_VM_SSH_CREDENTIAL_ID') ?: 'private-vm-ssh-key',
    System.getenv('PRIVATE_VM_SSH_USER') ?: 'bridgeops',
    '/bridgeops-ssh/bridgeops_vm',
    'BridgeOps VirtualBox Ubuntu VM SSH key'
)

// 4. Global non-secret environment variables
def envKeys = [
    'BACKEND_CALLBACK_URL',
    'ALLOWED_REPO_PREFIXES',
    'AWS_PROFILE',
    'AWS_REGION',
    'AWS_EC2_HOST',
    'AWS_EC2_SSH_USER',
    'AWS_EC2_APP_PORT',
    'AWS_LAMBDA_FUNCTION_NAME',
    'PRIVATE_VM_HOST',
    'PRIVATE_VM_SSH_USER',
    'PRIVATE_VM_SSH_PORT',
    'PRIVATE_VM_APP_PORT',
    'AWS_EC2_SSH_CREDENTIAL_ID',
    'PRIVATE_VM_SSH_CREDENTIAL_ID'
]
def globalNodeProps = instance.getGlobalNodeProperties()
def envPropList = globalNodeProps.getAll(EnvironmentVariablesNodeProperty.class)
def envProp = envPropList.isEmpty() ? new EnvironmentVariablesNodeProperty() : envPropList.get(0)
if (envPropList.isEmpty()) {
    globalNodeProps.add(envProp)
}
def envVars = envProp.getEnvVars()
envKeys.each { key ->
    def val = System.getenv(key)
    if (val != null && val.trim()) {
        envVars.put(key, val.trim())
    }
}

// 5. Provision or sync parameterised Pipeline job bridgeops-deploy
def jobName = System.getenv('JENKINS_JOB') ?: 'bridgeops-deploy'
def repoUrl = System.getenv('NEXORA_REPO_URL') ?: 'https://github.com/manthanexe/nexora.git'
def scm = new GitSCM(
    [new UserRemoteConfig(repoUrl, null, null, null)],
    [new BranchSpec('*/main')],
    null,
    null,
    []
)
def flowDef = new CpsScmFlowDefinition(scm, 'jenkins/Jenkinsfile')
flowDef.setLightweight(true)

def job = instance.getItem(jobName)
if (job == null) {
    job = instance.createProject(WorkflowJob.class, jobName)
    job.addProperty(new ParametersDefinitionProperty([
        new StringParameterDefinition('DEPLOYMENT_ID', '', 'Nexora deployment UUID'),
        new StringParameterDefinition('REPOSITORY_URL', '', 'Allowed Git repository URL'),
        new StringParameterDefinition('BRANCH', 'main', 'Git branch to deploy'),
        new ChoiceParameterDefinition('DEPLOYMENT_MODE', ['public', 'private', 'hybrid', 'lambda'] as String[], 'Deployment mode'),
        new ChoiceParameterDefinition('DEPLOYMENT_TARGET', ['aws_ec2', 'virtualbox', 'both', 'aws_lambda'] as String[], 'Deployment target'),
        new StringParameterDefinition('IMAGE_TAG', '', 'Deterministic Docker image tag or release version')
    ]))
    println("[BridgeOps] Created Pipeline job ${jobName}.")
} else {
    println("[BridgeOps] Synced Pipeline job ${jobName} SCM to ${repoUrl}.")
}
job.setDefinition(flowDef)
job.save()

instance.save()
println('[BridgeOps] Bootstrap completed.')
