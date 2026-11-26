# Cozyla photo API (the JSON API behind the web portal)

Status: unofficial and undocumented. Derived by reading the vendor web portal's JavaScript bundle (a React single-page
app) and confirmed by live use. Endpoint names, payloads and limits can change without notice.

## Transport and auth

- Base URL: `https://album-server.api.prod.mycozyla.com/`. Every call is `POST` with a JSON body.
- Authentication: an AWS Cognito user pool (region `us-east-1`) with email + password sign-in. The user pool id and web
  client id are public values embedded in the portal bundle (defaults in `config.py`).
  Social sign-in accounts have no password and cannot be used.
- Request headers: `Authorization: <Cognito id token>` and `username: <the id token's cognito:username claim>`.
- Responses: `{"code": "0", "result": ...}` on success; other `code` values carry a `message`.
  Some write calls return an empty body with HTTP 200 when the request shape is wrong, so treat an empty body as an error.

## Endpoints used

| Path | Body | Notes |
|---|---|---|
| `/gift-server/webClient/deviceList` | `{}` | Frames on the account (each has `deviceUid`, `deviceName`) |
| `/gift-server/webClient/deviceChannelList` | `{deviceUid}` | Albums ("channels"). Hide types `clock`, `recommendation`, `gallery`. Photo albums are `localPhoto`, `photo`, and the shared album `FamilyShare` |
| `/gift-server/webClient/createNewChannel` | `{channelName, deviceUid, channelOrder, channelType: "localPhoto"}` | `channelOrder` = highest existing + 1 |
| `/gift-server/webClient/deviceChannelMediaList` | `{deviceUid, channelUid, channelType, pageNum, pageSize}` | `channelType` is required. Items have `fileName`, `fileWidth`, `fileHeight`, `mediaUid`, `imgHash`, `uploadDate` |
| `/gift-server/webClient/generatePresignedUrl` | `{fileName, file: <base64 JPEG>}` | Despite the name it uploads the content. Returns `file_key`, `imgHash`, `fileSize` |
| `/gift-server/webClient/webUpload/upload` | see below | Registers uploaded files into an album |
| `/gift-server/webClient/bathDelMedia` | `{deviceUid, channelUid, mediaType: "localPhoto", mediaUidList}` | Delete photos (not used by the tool) |

`webUpload/upload` body:

```json
{
  "deviceUid": "...", "channelUid": "...", "channelName": "...", "channelType": "FamilyShare",
  "uploadBatchId": "<client-generated, same for one run>", "isOver": false,
  "mediaDetailDtoList": [{
    "fileType": "localPhoto", "fileName": "IMG.jpg", "direction": 0,
    "filePath": "<file_key from the upload step>", "width": 1920, "height": 1280,
    "originImgHash": "<sha256 of the original file>", "imgHash": "<from the upload step>",
    "fileSize": "<from the upload step>", "createDate": 1700000000000,
    "location": "", "longitude": "", "latitude": ""
  }]
}
```

The portal registers in chunks of 100 and sets `isOver: true` on the last chunk; this tool does the same.
`direction` is 1 for landscape, 0 for portrait.

## Behaviours worth knowing

- **Body size limit.** Request bodies over about 1 MiB are rejected with HTTP 413. Because the upload is base64 inside JSON,
  that is roughly 780 KB of JPEG. A 773 KB file passed and an 820 KB file failed in testing, and files the vendor's own
  apps upload stay under about 730 KB. The tool therefore caps output at 740 KB.
- **No server-side dedupe.** Uploading the same file twice creates two entries with identical `imgHash`.
- **Shared album.** Items in the `FamilyShare` album have `fileType: "localPhoto"`, so photos can be registered into it
  the same way as into a normal album.
- **Frame display.** Uploaded photos appear in the frame's slideshow after the frame syncs; the tool does not wait for it.

## Not used, but present in the vendor apps

`device/reset` and the shadow `action_reset` (see [limitations](limitations.md)) are destructive "reset frame" flows.
Never call them from automation.
