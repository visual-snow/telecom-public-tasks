db.subscribers.updateOne(
  {imsi: "REPLACE_IMSI"},
  {$set: {
    imsi: "REPLACE_IMSI",
    msisdn: [],
    imeisv: [],
    mme_host: [],
    mme_realm: [],
    purge_flag: [],
    security: {
      k: "REPLACE_KEY",
      amf: "8000",
      op: null,
      opc: "REPLACE_OPC"
    },
    ambr: {
      uplink: {value: REPLACE_AMBR_UL_VALUE, unit: REPLACE_AMBR_UL_UNIT},
      downlink: {value: REPLACE_AMBR_DL_VALUE, unit: REPLACE_AMBR_DL_UNIT}
    },
    slice: [{
      sst: REPLACE_SST,
      sd: "REPLACE_SD",
      default_indicator: true,
      session: [{
        name: "REPLACE_DNN",
        type: 3,
        dnn: "REPLACE_DNN",
        qos: {
          index: REPLACE_5QI,
          arp: {
            priority_level: REPLACE_ARP,
            pre_emption_capability: 1,
            pre_emption_vulnerability: 1
          }
        },
        ambr: {
          uplink: {value: REPLACE_AMBR_UL_VALUE, unit: REPLACE_AMBR_UL_UNIT},
          downlink: {value: REPLACE_AMBR_DL_VALUE, unit: REPLACE_AMBR_DL_UNIT}
        }
      }]
    }],
    access_restriction_data: 32,
    subscriber_status: 0,
    network_access_mode: 0
  }},
  {upsert: true}
)
