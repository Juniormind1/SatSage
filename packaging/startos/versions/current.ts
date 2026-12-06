import { VersionInfo } from '@start9labs/start-sdk'

/** Package-Version = App-VERSION aus dem Repo-Root, Revision :0. */
export const current = VersionInfo.of({
  version: '1.0.3:0',
  releaseNotes: {
    en_US:
      'SatSage 1.0.3. The quantum exposure card shows which UTXOs have a visible public key: red, latent (several UTXOs on a never-spent address), yellow (history incomplete) and green. After a spend, nested SegWit and P2WSH multisig count as red too. The list is grouped by address. New button PSBT: moves all red UTXOs to fresh addresses of the same wallet, per address or per wallet, as unsigned PSBTs with RBF. Hot release for urgency: the PSBT move is tested on regtest only, not with real wallets or hardware wallets.',
    de_DE:
      'SatSage 1.0.3. Die Karte Quanten-Exposition zeigt, bei welchen UTXOs der Pubkey sichtbar ist: rot, latent (mehrere UTXOs auf einer nie ausgegebenen Adresse), gelb (Verlauf unvollständig) und grün. Nested SegWit und P2WSH-Multisig sind nach einem Spend ebenfalls rot. Die Liste ist nach Adresse gruppiert. Neuer Knopf PSBT: zieht alle roten UTXOs auf frische Adressen derselben Wallet um, adressweise oder walletweise, als unsignierte PSBTs mit RBF. Hot Release wegen Dringlichkeit: Der PSBT-Umzug ist nur im Regtest getestet, nicht mit echten Wallets oder Hardware-Wallets.',
  },
  migrations: {},
}).satisfies('0.1.0:0')
