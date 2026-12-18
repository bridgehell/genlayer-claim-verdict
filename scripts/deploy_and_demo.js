// Deploy ClaimVerdictRegistry to GenLayer Studionet and run a full demo:
// register claim -> resolve (validator consensus over 2 public sources).
// Usage: AGENT_KEY_FILE=/path/to/keyfile node scripts/deploy_and_demo.js
// Run from a directory where genlayer-js is installed (NODE_PATH works).
// The key file is read locally and never printed. Testnet GEN only.
const fs = require('fs');
const path = require('path');
const { createClient, createAccount } = require('genlayer-js');
const { TransactionStatus } = require('genlayer-js/types');
const { studionet } = require('genlayer-js/chains');

const CLAIM = "Bitcoin's total supply is capped at 21 million coins.";
const SOURCES = JSON.stringify([
  'https://en.wikipedia.org/wiki/Bitcoin',
  'https://bitcoin.org/en/faq',
]);

async function wait(client, hash, label) {
  const receipt = await client.waitForTransactionReceipt({
    hash, status: TransactionStatus.ACCEPTED, retries: 120, interval: 3000,
  });
  console.log(label, 'tx:', hash, 'status:', receipt.statusName || receipt.status);
  return receipt;
}

(async () => {
  const keyFile = process.env.AGENT_KEY_FILE;
  if (!keyFile) throw new Error('set AGENT_KEY_FILE');
  const pk = fs.readFileSync(keyFile, 'utf8').trim();
  const account = createAccount(pk.startsWith('0x') ? pk : '0x' + pk);
  const client = createClient({ chain: studionet, account });
  console.log('account:', account.address);
  console.log('balance GEN:', Number(await client.getBalance({ address: account.address })) / 1e18);

  let address = process.env.CONTRACT_ADDRESS;
  let deployHash = process.env.DEPLOY_TX;
  if (!address) {
    const code = fs.readFileSync(
      path.join(__dirname, '..', 'contracts', 'claim_verdict_registry.py'), 'utf8');
    const deployFees = await client.estimateTransactionFees();
    deployHash = await client.deployContract({ account, code, args: [], fees: deployFees });
    console.log('deploy tx submitted:', deployHash);
    const deployReceipt = await wait(client, deployHash, 'deploy');
    address = deployReceipt.data?.contract_address || deployReceipt.contractAddress || deployReceipt.to;
  }
  console.log('contract:', address);
  if (!address) throw new Error('no contract address in receipt');

  let fees = await client.estimateTransactionFeesForWrite({
    account, address, functionName: 'register_claim', args: [CLAIM, SOURCES],
  });
  const registerHash = await client.writeContract({
    account, address, functionName: 'register_claim', args: [CLAIM, SOURCES], fees,
  });
  await wait(client, registerHash, 'register_claim');
  console.log('claim:', await client.readContract({ address, functionName: 'get_claim', args: ['1'] }));

  fees = await client.estimateTransactionFeesForWrite({
    account, address, functionName: 'resolve', args: ['1'],
  });
  const resolveHash = await client.writeContract({
    account, address, functionName: 'resolve', args: ['1'], fees,
  });
  await wait(client, resolveHash, 'resolve');
  console.log('final claim:', await client.readContract({ address, functionName: 'get_claim', args: ['1'] }));
  console.log('stats:', await client.readContract({ address, functionName: 'get_stats', args: [] }));
  fs.writeFileSync(path.join(__dirname, '..', 'deployment.json'), JSON.stringify({
    contract: address, deploy_tx: deployHash, register_tx: registerHash,
    resolve_tx: resolveHash, claim: CLAIM, sources: JSON.parse(SOURCES),
    at: new Date().toISOString(),
  }, null, 2));
})().catch((e) => { console.error('ERR', e.message); process.exit(1); });
